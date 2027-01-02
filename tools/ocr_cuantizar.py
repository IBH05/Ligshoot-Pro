"""Genera core/models: el lector y el buscador de renglones a 8 bits.

    pip install nncf
    python tools/ocr_cuantizar.py

Parte de los modelos que trae RapidOCR (PP-OCRv6, licencia Apache 2.0) y los
ajusta con renglones y pantallas inventados, distintos de los que usan
tools/ocr_renglones.py y tools/ocr_pantallas.py para medir. Hay que repetirlo si
RapidOCR cambia el modelo; mientras tanto la app usa el original.
"""

import re
import sys
import types
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import line_reader, ocr_engine, text_finder  # noqa: E402 - sin telemetría de OpenVINO
from ocr_pantallas import screen  # noqa: E402
from ocr_renglones import ASIAN, LATIN, fonts, sample  # noqa: E402

# Letras asiáticas: 16.255 de las 18.710 que conoce el lector.
FAR = re.compile("[\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef\U00020000-\U0003ffff]")
GROUPS = 256        # letras asiáticas «de muestra»; separar también los símbolos no gana
# Cuánto puede quedar por debajo la mejor de muestra sin que se miren todas. Con
# -16 ya se escapaban 3 de 2.600 letras chinas y japonesas; con -20, ninguna o una.
CAUTION = -22.0


class Silent:
    """NNCF exige el paquete de telemetría: este no envía nada."""

    def __init__(self, *_args, **_options):
        pass

    def __getattr__(self, _name):
        return lambda *_args, **_options: None


def _save(model, path, settings):
    import openvino as ov
    model.set_rt_info(line_reader.source(settings)[1], "quicksnap_origin")
    path.parent.mkdir(exist_ok=True)
    ov.save_model(model, path, compress_to_fp16=True)
    print(f"{path.name}: {path.with_suffix('.bin').stat().st_size / 1e6:.1f} MB")


def reader():
    import nncf
    import openvino as ov
    settings = ocr_engine._build("openvino", detector=False).cfg.Rec
    rng = np.random.default_rng(1)
    latin, asian = fonts(LATIN), fonts(ASIAN)
    images = [sample(rng, latin, asian)[1] for _ in range(300)]
    model = ov.Core().read_model(line_reader._original(settings))
    layers = [op.get_friendly_name() for op in model.get_ordered_ops()
              if op.get_type_name() == "Convolution"]
    light = nncf.quantize(
        model,
        nncf.Dataset([line_reader._prepare(i, i.shape[1] / i.shape[0]) for i in images]),
        subset_size=len(images), preset=nncf.QuantizationPreset.MIXED,
        model_type=nncf.ModelType.TRANSFORMER,
        # Las tres primeras capas ven los píxeles: a 8 bits se pierden tildes, un
        # 10 % más de renglones con fallos. Elegir entre 18.710 letras (MatMul)
        # no gana velocidad y ocupa más.
        ignored_scope=nncf.IgnoredScope(names=layers[:3], types=["MatMul"]))
    _save(choose_letters(light), line_reader.LIGHT, settings)


def _constant(value):
    node = value.get_node()
    while node.get_type_name() != "Constant":
        node = node.input_value(0).get_node()
    return node.data.astype(np.float32)


def _centers(rows, count, rounds=12):
    """k-medias: unas pocas letras que representan a todas."""
    chosen = rows[np.random.default_rng(0).choice(len(rows), count, False)].copy()
    squares = (rows ** 2).sum(1)[:, None]
    for _ in range(rounds):
        nearest = (squares - 2 * rows @ chosen.T + (chosen ** 2).sum(1)).argmin(1)
        for i in range(count):
            if (nearest == i).any():
                chosen[i] = rows[nearest == i].mean(0)
    return chosen


def choose_letters(model):
    """El mismo modelo, pero ya da la letra y su seguridad en cada paso.

    Antes comparaba cada paso con las 18.710 letras y devolvía 6 MB por renglón.
    Ahora mira las latinas, cirílicas y signos, y 256 asiáticas de muestra; solo
    donde alguna se acerca compara con las demás. El resultado es el mismo.
    """
    import openvino as ov
    import openvino.opset13 as op
    product = [n for n in model.get_ordered_ops() if n.get_type_name() == "MatMul"][-1]
    addition = next(iter(product.output(0).get_target_inputs())).get_node()
    weights, bias = _constant(product.input_value(1)).T, _constant(addition.input_value(1)).ravel()
    information = model.get_rt_info()["framework"]["character"].value
    letters = ["", *information.splitlines()]
    letters += [""] * (len(bias) - len(letters))
    far = np.array([bool(FAR.match(letter)) for letter in letters])
    near, far = np.flatnonzero(~far), np.flatnonzero(far)
    groups = _centers(np.c_[weights[far], bias[far]], GROUPS)

    def fixed(value):
        return op.constant(np.ascontiguousarray(value))

    def scores(steps, table, extra):
        return op.add(op.matmul(steps, fixed(table), False, True), fixed(extra))

    def best(values):
        """La mayor, cuál es, y el logaritmo de la suma (para la seguridad)."""
        top = op.topk(values, op.constant(1), -1, "max", "none", "i32")
        high = op.squeeze(top.output(0), last)
        spread = op.exp(op.subtract(values, top.output(0)))
        return high, op.squeeze(top.output(1), last), op.add(
            high, op.log(op.reduce_sum(spread, last, False)))

    first, last = fixed(np.array([0])), fixed(np.array([-1]))
    steps = op.squeeze(product.input_value(0), first)
    high, which, total = best(scores(steps, weights[near], bias[near]))
    hint = op.reduce_max(scores(steps, groups[:, :-1], groups[:, -1]), last, False)
    doubtful = op.squeeze(op.non_zero(
        op.greater(op.subtract(hint, high), fixed(np.float32(CAUTION))), "i64"), first)
    high2, which2, total2 = best(scores(op.gather(steps, doubtful, first), weights[far], bias[far]))

    axis = fixed(np.array(0))
    nothing = op.broadcast(fixed(np.float32(-1e9)), op.shape_of(high))
    high2, total2 = (op.scatter_update(nothing, doubtful, v, axis) for v in (high2, total2))
    which2 = op.scatter_update(op.broadcast(fixed(np.int32(0)), op.shape_of(high)), doubtful,
                               op.gather(fixed(far.astype(np.int32)), which2, axis), axis)
    letter = op.select(op.greater(high2, high), which2,
                       op.gather(fixed(near.astype(np.int32)), which, axis))
    top = op.maximum(total, total2)
    everything = op.add(top, op.log(op.add(op.exp(op.subtract(total, top)),
                                           op.exp(op.subtract(total2, top)))))
    sure = op.exp(op.subtract(op.maximum(high, high2), everything))
    new = ov.Model([op.result(letter), op.result(sure)], model.get_parameters(), "lector")
    new.set_rt_info(information, ["framework", "character"])
    return new


def finder():
    import nncf
    import openvino as ov
    from openvino.preprocess import PrePostProcessor
    from rapidocr.ch_ppocr_det.utils import DetPreProcess
    settings = ocr_engine._build("openvino", detector=False).cfg.Det
    prepare = DetPreProcess(settings.limit_side_len, settings.limit_type, settings.mean, settings.std)
    rng = np.random.default_rng(100)
    images = [prepare(screen(rng)[0]) for _ in range(40)]
    model = ov.Core().read_model(line_reader._original(settings))
    layers = {kind: [op.get_friendly_name() for op in model.get_ordered_ops()
                     if op.get_type_name() == kind]
              for kind in ("Convolution", "ConvolutionBackpropData", "GroupConvolution")}
    light = nncf.quantize(
        model, nncf.Dataset(images), subset_size=len(images),
        preset=nncf.QuantizationPreset.PERFORMANCE,
        # Solo las convoluciones normales: en lo demás se iba una quinta parte del
        # tiempo en pasar de bytes a decimales y al revés. Las que ven los píxeles
        # y las que dibujan el resultado, como estaban.
        ignored_scope=nncf.IgnoredScope(
            names=layers["Convolution"][:3] + layers["ConvolutionBackpropData"]
            + layers["GroupConvolution"],
            types=["Add", "Multiply", "Concat", "MaxPool", "AvgPool", "Interpolate", "ReduceMean"],
            validate=False))
    steps = PrePostProcessor(light)     # la imagen entra tal cual, en bytes
    steps.input().tensor().set_element_type(ov.Type.u8).set_layout(ov.Layout("NHWC"))
    steps.input().model().set_layout(ov.Layout("NCHW"))
    steps.input().preprocess().convert_element_type(ov.Type.f32).mean(
        [255 * float(v) for v in settings.mean]).scale([255 * float(v) for v in settings.std])
    _save(steps.build(), text_finder.LIGHT, settings)


def main():
    sys.modules["openvino_telemetry"] = types.SimpleNamespace(Telemetry=Silent)
    reader()
    finder()


if __name__ == "__main__":
    main()

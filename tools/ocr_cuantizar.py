"""Genera core/models/PP-OCRv6_rec_small_int8: el lector a 8 bits.

    pip install nncf
    python tools/ocr_cuantizar.py

Parte del modelo que trae RapidOCR (PP-OCRv6, licencia Apache 2.0) y lo ajusta
con renglones inventados, distintos de los de tools/ocr_renglones.py. Hay que
repetirlo si RapidOCR cambia el modelo; mientras tanto la app usa el original.
"""

import sys
import types
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import line_reader, ocr_engine  # noqa: E402,F401 - quita la telemetría de OpenVINO
from ocr_renglones import ASIAN, LATIN, fonts, sample  # noqa: E402


class Silent:
    """NNCF exige el paquete de telemetría: este no envía nada."""

    def __init__(self, *_args, **_options):
        pass

    def __getattr__(self, _name):
        return lambda *_args, **_options: None


def main():
    sys.modules["openvino_telemetry"] = types.SimpleNamespace(Telemetry=Silent)
    import nncf
    import openvino as ov
    from rapidocr.inference_engine.openvino import OpenVINOInferSession

    engine = ocr_engine._build("openvino", detector=False)
    path, origin = line_reader._model_path(OpenVINOInferSession, engine.cfg.Rec)
    rng = np.random.default_rng(1)
    latin, asian = fonts(LATIN), fonts(ASIAN)
    images = [sample(rng, latin, asian)[1] for _ in range(300)]
    model = ov.Core().read_model(path)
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
    light.set_rt_info(origin, "quicksnap_origin")
    line_reader.LIGHT.parent.mkdir(exist_ok=True)
    ov.save_model(light, line_reader.LIGHT, compress_to_fp16=True)
    print(f"{line_reader.LIGHT}: {line_reader.LIGHT.with_suffix('.bin').stat().st_size >> 20} MB")


if __name__ == "__main__":
    main()

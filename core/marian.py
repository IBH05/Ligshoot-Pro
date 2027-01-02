"""Motor para los traductores pequeños de Firefox, con OpenVINO.

Son modelos Marian a 8 bits (`model.*.intgemm.alphas.bin`): un codificador y un
decodificador SSRU. OpenVINO no los lee, así que aquí se abre el archivo y se
arma la misma red con sus piezas, que la app ya lleva para el lector.
"""

import math
import re
import struct

import numpy as np

from core import stopping

F32 = np.float32
_FLOAT, _BYTES = 0x404, 0x4101      # tipos de Marian: decimales y 8 bits
LONGEST = 2         # la traducción no pasa del doble de fichas que el original
NEVER = -1e9        # lo que se suma para no atender a un hueco


def read_weights(data):
    """{nombre: (tipo, forma, bytes)} de un archivo binario de Marian."""
    version, count = struct.unpack_from("<QQ", data, 0)
    if version != 1:
        raise ValueError("El modelo de traducción no tiene el formato esperado")
    headers = [struct.unpack_from("<QQQQ", data, 16 + 32 * i) for i in range(count)]
    place, names, shapes, found = 16 + 32 * count, [], [], {}
    for length, *_ in headers:
        names.append(bytes(data[place:place + length - 1]).decode())
        place += length
    for _, _, axes, _ in headers:
        shapes.append(struct.unpack_from(f"<{axes}i", data, place))
        place += 4 * axes
    place += 8 + struct.unpack_from("<Q", data, place)[0]       # relleno
    for name, (_, kind, _, size), shape in zip(names, headers, shapes):
        found[name] = kind, shape, data[place:place + size]
        place += size
    return found


def _settings(text):
    """Lo que hace falta del YAML que lleva dentro: solo «clave: valor»."""
    return dict(re.findall(r"^([\w-]+): *(.+?) *$", text, re.MULTILINE))


class _Network:
    """Las dos redes, con los pesos tal como vienen."""

    def __init__(self, weights):
        import openvino.opset13 as op
        self.op, self.weights = op, weights
        settings = _settings(bytes(weights["special:model.yml"][2]).rstrip(b"\0").decode())
        expected = {"type": "transformer", "transformer-decoder-autoreg": "rnn", "dec-cell": "ssru",
                    "transformer-postprocess": "dan", "transformer-ffn-activation": "relu",
                    "tied-embeddings-all": "true"}
        wrong = [key for key, value in expected.items() if settings.get(key) != value]
        if wrong:
            raise ValueError(f"Modelo de traducción no admitido: {', '.join(wrong)}")
        self.size, self.heads = int(settings["dim-emb"]), int(settings["transformer-heads"])
        self.encoders, self.decoders = int(settings["enc-depth"]), int(settings["dec-depth"])

    def numbers(self, name):
        kind, shape, data = self.weights[name]
        if kind != _FLOAT:
            raise ValueError(f"{name}: se esperaban decimales")
        return np.frombuffer(data, F32, math.prod(shape)).reshape(shape)

    def _bytes(self, name):
        """(pesos de -127 a 127, por cuánto se multiplicaron)."""
        kind, shape, data = self.weights[name]
        if kind != _BYTES:
            raise ValueError(f"{name}: se esperaban 8 bits")
        count = math.prod(shape)
        values = np.frombuffer(data, np.int8, count)
        # Menos las palabras, todas las matrices se guardan traspuestas.
        return values.reshape(shape if name == "Wemb" else shape[::-1]), struct.unpack_from("<f", data, count)[0]

    def _times(self, x, name, range_name):
        """x · pesos, los dos a 8 bits: el rango de x también viene medido."""
        op = self.op
        kind, _, data = self.weights[range_name + "_QuantMultA"]
        top = 127 / struct.unpack_from("<f", data, 0 if kind == _FLOAT else 1)[0]
        low = F32(-top * 128 / 127)
        x = op.fake_quantize(x, low, F32(top), low, F32(top), 256)
        values, scale = self._bytes(name)
        table = op.multiply(op.convert(op.constant(values), F32),
                            op.constant(np.full((values.shape[0], 1), 1 / scale, F32)))
        return op.matmul(x, table, False, True)

    def _linear(self, x, name, bias=None):
        y = self._times(x, name, name)
        return self.op.add(y, self.op.constant(self.numbers(bias)[0])) if bias else y

    def _normal(self, x, name):
        op = self.op
        x = op.mvn(x, op.constant(np.array([-1], np.int64)), True, 1e-6, "inside_sqrt")
        return op.add(op.multiply(x, op.constant(self.numbers(name + "_ln_scale")[0])),
                      op.constant(self.numbers(name + "_ln_bias")[0]))

    def _split(self, x):
        op = self.op
        x = op.reshape(x, op.constant(np.array([0, 0, self.heads, self.size // self.heads])), True)
        return op.transpose(x, op.constant(np.array([0, 2, 1, 3])))

    def _attend(self, query, key, value, mask, name):
        op = self.op
        weight = op.multiply(op.matmul(query, key, False, True),
                             op.constant(F32(math.sqrt(self.heads / self.size))))
        x = op.matmul(op.softmax(op.add(weight, mask), -1), value, False, False)
        x = op.reshape(op.transpose(x, op.constant(np.array([0, 2, 1, 3]))),
                       op.constant(np.array([0, 0, self.size])), True)
        return self._linear(x, name + "_Wo", name + "_bo")

    def _forward(self, x, name):
        op = self.op
        y = self._linear(op.relu(self._linear(x, name + "_W1", name + "_b1")), name + "_W2", name + "_b2")
        return self._normal(op.add(x, y), name + "_ffn")

    def _embed(self, pieces):
        op = self.op
        values, scale = self._bytes("Wemb")
        return op.multiply(op.convert(op.gather(op.constant(values), pieces, op.constant(0)), F32),
                           op.constant(F32(math.sqrt(self.size) / scale)))

    def encoder(self):
        """(fichas, posiciones, huecos) -> clave y valor para cada capa del decodificador."""
        import openvino as ov
        op = self.op
        pieces = op.parameter([-1, -1], np.int32)
        places, mask = op.parameter([1, -1, self.size], F32), op.parameter([-1, 1, 1, -1], F32)
        x = op.add(self._embed(pieces), places)
        for layer in range(1, self.encoders + 1):
            name = f"encoder_l{layer}_self"
            views = [self._split(self._linear(x, f"{name}_W{c}", f"{name}_b{c}")) for c in "qkv"]
            x = self._normal(op.add(x, self._attend(*views, mask, name)), name + "_Wo")
            x = self._forward(x, f"encoder_l{layer}_ffn")
        views = [self._split(self._linear(x, f"decoder_l{layer}_context_W{c}", f"decoder_l{layer}_context_b{c}"))
                 for layer in range(1, self.decoders + 1) for c in "kv"]
        return ov.Model([op.result(view) for view in views], [pieces, places, mask], "encoder")

    def decoder(self):
        """Una ficha más: (anterior, 0 al empezar, posición, huecos, memoria, claves y valores)
        -> (ficha siguiente, memoria)."""
        import openvino as ov
        op = self.op
        piece, started = op.parameter([-1, 1], np.int32), op.parameter([], F32)
        place, mask = op.parameter([1, 1, self.size], F32), op.parameter([-1, 1, 1, -1], F32)
        memory = [op.parameter([-1, 1, self.size], F32) for _ in range(self.decoders)]
        views = [op.parameter([-1, self.heads, -1, self.size // self.heads], F32) for _ in range(2 * self.decoders)]
        x, kept = op.add(op.multiply(self._embed(piece), started), place), []
        for layer in range(self.decoders):
            name = f"decoder_l{layer + 1}"
            forget = op.sigmoid(self._linear(x, name + "_rnn_Wf", name + "_rnn_bf"))
            new = self._linear(x, name + "_rnn_W")
            state = op.add(op.multiply(forget, op.subtract(memory[layer], new)), new)
            kept.append(state)
            x = self._normal(op.add(x, op.relu(state)), name + "_rnn_ffn")
            query = self._split(self._linear(x, name + "_context_Wq", name + "_context_bq"))
            x = self._normal(op.add(x, self._attend(
                query, views[2 * layer], views[2 * layer + 1], mask, name + "_context")), name + "_context_Wo")
            x = self._forward(x, name + "_ffn")
        x = op.reshape(x, op.constant(np.array([-1, self.size])), False)
        likely = op.add(self._times(x, "Wemb", "none"), op.constant(self.numbers("decoder_ff_logit_out_b")[0]))
        best = op.topk(likely, op.constant(1), -1, "max", "none", "i32").output(1)
        return ov.Model([op.result(best), *map(op.result, kept)],
                        [piece, started, place, mask, *memory, *views], "decoder")


def _places(count, size):
    """Las posiciones: primero los senos y luego los cosenos."""
    angles = np.arange(count)[:, None] * np.exp(-math.log(10000) / (size / 2 - 1) * np.arange(size // 2))
    return np.concatenate([np.sin(angles), np.cos(angles)], 1).astype(F32)


class Translator:
    """Traduce tandas de frases. Una tanda cada vez: no es para varios hilos."""

    def __init__(self, model, vocabulary, threads=0):
        import openvino as ov
        import sentencepiece
        with open(model, "rb") as file:
            network = _Network(read_weights(memoryview(file.read())))
        core = ov.Core()
        options = {"PERFORMANCE_HINT": "LATENCY", "NUM_STREAMS": "1", "INFERENCE_PRECISION_HINT": "f32",
                   **({"INFERENCE_NUM_THREADS": str(threads)} if threads else {})}
        self._encode, self._decode = (core.compile_model(part, "CPU", options).create_infer_request()
                                      for part in (network.encoder(), network.decoder()))
        self._size, self._layers = network.size, network.decoders
        self._places = _places(64, self._size)
        self._pieces = sentencepiece.SentencePieceProcessor(model_file=str(vocabulary))
        self._end, self._unknown = self._pieces.piece_to_id("</s>"), self._pieces.unk_id()

    def split(self, text):
        return self._pieces.encode(text)

    def translate(self, sentences, batch=32):
        """Las traducciones, en el mismo orden."""
        sources = [self._pieces.encode(sentence) + [self._end] for sentence in sentences]
        order = sorted(range(len(sources)), key=lambda i: -len(sources[i]))
        found = [""] * len(sources)
        for start in range(0, len(order), batch):   # juntas las de largo parecido
            stopping.check()
            group = order[start:start + batch]
            for i, pieces in zip(group, self._run([sources[i] for i in group])):
                found[i] = self._pieces.decode([p for p in pieces if p != self._unknown])
        return found

    def _run(self, sources):
        from openvino import Tensor
        longest, count = max(map(len, sources)), len(sources)
        limits = [LONGEST * len(source) + 10 for source in sources]
        limit = max(limits)
        if limit > len(self._places):
            self._places = _places(limit, self._size)
        pieces, mask = np.zeros((count, longest), np.int32), np.full((count, 1, 1, longest), NEVER, F32)
        for i, source in enumerate(sources):
            pieces[i, :len(source)], mask[i, ..., :len(source)] = source, 0
        self._encode.infer([pieces, self._places[None, :longest], mask])
        decode, layers = self._decode, self._layers
        decode.set_input_tensor(3, Tensor(mask))
        for i in range(2 * layers):
            decode.set_input_tensor(4 + layers + i, self._encode.get_output_tensor(i))
        previous = np.zeros((count, 1), np.int32)
        memory = [np.zeros((count, 1, self._size), F32) for _ in range(layers)]
        found, going = [[] for _ in sources], np.ones(count, bool)
        for step in range(limit):
            stopping.check()
            decode.set_input_tensor(0, Tensor(previous))
            decode.set_input_tensor(1, Tensor(np.array(step > 0, F32)))
            decode.set_input_tensor(2, Tensor(self._places[None, step:step + 1].copy()))
            for i, state in enumerate(memory):
                decode.set_input_tensor(4 + i, Tensor(state))
            decode.infer()
            previous = decode.get_output_tensor(0).data.astype(np.int32)
            for i in np.flatnonzero(going):
                if previous[i, 0] == self._end or step >= limits[i]:
                    going[i] = False
                else:
                    found[i].append(int(previous[i, 0]))
            if not going.any():
                break
            memory = [decode.get_output_tensor(1 + i).data.copy() for i in range(layers)]
        return found

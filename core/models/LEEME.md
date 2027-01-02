# Modelos propios

`PP-OCRv6_det_small_int8` (busca los renglones) y `PP-OCRv6_rec_small_int8` (los lee) son los
modelos PP-OCRv6 *small* de [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) (derechos de
Baidu y los autores de PaddleOCR), tal como los distribuye
[RapidOCR](https://github.com/RapidAI/RapidOCR), bajo la licencia Apache 2.0 (`LICENSE`).

**Modificados** con `tools/ocr_cuantizar.py`: pasados a 8 bits y al formato de OpenVINO. Además,
el buscador recibe la imagen sin preparar y el lector ya elige la letra de cada paso. Si RapidOCR
cambia los originales, la app deja de usar estos y hay que volver a generarlos.

`idiomas_latinos.npz` reconoce en qué idioma está un texto. Es propio: lo genera
`tools/idiomas_detector.py` a partir de las traducciones de una veintena de paquetes de Python
con licencias BSD, MIT y Apache 2.0 (la lista está en el programa). Solo guarda pesos, no textos.

`idiomas.json` no es un modelo: dice de dónde se descargan los de la traducción rápida, que son
de Mozilla (MPL 2.0), y qué huella tienen. Lo genera `tools/idiomas_catalogo.py`.

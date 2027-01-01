# Modelos propios

`PP-OCRv6_rec_small_int8` es el lector de texto PP-OCRv6 *small* de
[PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) (derechos de Baidu y los autores de
PaddleOCR), tal como lo distribuye [RapidOCR](https://github.com/RapidAI/RapidOCR), bajo la
licencia Apache 2.0 (`LICENSE`).

**Modificado**: está pasado a 8 bits y al formato de OpenVINO con `tools/ocr_cuantizar.py`.
Si RapidOCR cambia el original, la app deja de usar este y hay que volver a generarlo.

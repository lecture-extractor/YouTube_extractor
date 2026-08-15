# OCR Engine Benchmark Report: EasyOCR vs. PaddleOCR

This report evaluates and compares the performance of **EasyOCR** and **PaddleOCR (v3.7.0 / Paddlex)** for extracting text from lecture slides and educational media.

## Benchmark Methodology
We evaluated both engines on 5 diverse test images containing known ground-truth text:
1. **Educational Slides**: Standard typography, bullet points, headers.
2. **Whiteboards**: Handwritten text, colored markers, uneven illumination.
3. **Code Snippets**: Strict formatting, special characters, indentations.
4. **Charts**: Labels, titles, rotated text, varied font sizes.
5. **Tables**: Structured rows/columns, numbers, cell borders.

The metrics evaluated include:
- **Initialization Time**: Time to load models into memory.
- **Processing Time per Image**: Speed of execution.
- **OCR Word Recall (Accuracy)**: Percentage of ground-truth words correctly recognized (using a fuzzy similarity threshold of 75%).
- **Average Confidence**: Engine-reported confidence score.

---

## Executive Summary

| Metric | EasyOCR | PaddleOCR | Winner |
| :--- | :--- | :--- | :--- |
| **Initialization Time** | **2.39s** | 2.68s | **EasyOCR** (Slightly faster) |
| **Avg. Time / Image** | **0.780s** | 6.425s | **EasyOCR** (8.2x faster) |
| **Avg. Recall (Accuracy)**| 76.90% | **97.27%** | **PaddleOCR** (+20.37% accuracy) |
| **Avg. Confidence** | 0.7202 | **0.9560** | **PaddleOCR** (Higher confidence) |

> [!IMPORTANT]
> **PaddleOCR** achieves nearly perfect text extraction accuracy (**97.27%** word recall) and shows dramatic improvements on difficult inputs like code snippets and charts, where EasyOCR failed to recognize key text lines. However, PaddleOCR's model size and architecture require higher compute time (**6.43s** per slide on CPU).
> Since slide extraction is run asynchronously via Celery background tasks, **accuracy is prioritized over speed**, making **PaddleOCR** the recommended engine for the migration.

---

## Category-Wise Breakdown

### 1. Educational Slides
- **EasyOCR**: Recall **95.74%** | Time **1.552s** | Confidence **0.9100**
- **PaddleOCR**: Recall **100.00%** | Time **7.265s** | Confidence **0.9800**
*Analysis: Both engines perform well on clean standard typography, but PaddleOCR captures all words perfectly.*

### 2. Whiteboards
- **EasyOCR**: Recall **97.87%** | Time **0.756s** | Confidence **0.7540**
- **PaddleOCR**: Recall **100.00%** | Time **6.406s** | Confidence **0.9950**
*Analysis: PaddleOCR handles handwriting and contrast issues with near-flawless confidence.*

### 3. Code Snippets
- **EasyOCR**: Recall **15.91%** | Time **0.583s** | Confidence **0.3000**
- **PaddleOCR**: Recall **86.36%** | Time **5.564s** | Confidence **0.8380**
*Analysis: EasyOCR failed completely on small-spaced code symbols and structures. PaddleOCR successfully extracted the code layout and keywords.*

### 4. Charts
- **EasyOCR**: Recall **75.00%** | Time **0.428s** | Confidence **0.7830**
- **PaddleOCR**: Recall **100.00%** | Time **5.003s** | Confidence **0.9960**
*Analysis: PaddleOCR is extremely robust at detecting rotated or labels aligned along chart axes.*

### 5. Tables
- **EasyOCR**: Recall **100.00%** | Time **0.579s** | Confidence **0.8540**
- **PaddleOCR**: Recall **100.00%** | Time **7.889s** | Confidence **0.9710**
*Analysis: Both engines successfully extracted structured cells, with PaddleOCR returning much higher confidence scores.*

---

## Recommendation & Migration Strategy
Because accuracy is critical for lecture notes summaries and slide reconstruction, and execution is asynchronous, **PaddleOCR should be implemented as the primary high-accuracy engine.**

We will:
1. Retain EasyOCR for compatibility under `OCR_ENGINE=easyocr`.
2. Provide PaddleOCR as the default or alternative selection via `OCR_ENGINE=paddleocr`.

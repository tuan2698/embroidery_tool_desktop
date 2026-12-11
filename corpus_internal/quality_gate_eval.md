# Đánh giá Tái lập Model Quality Gate

- **Model:** `corpus_internal/quality-gate-internal.json.gz` (`5962` bytes, SHA-256 `b58c38115ca67755...`)
- **Tập đánh giá:** `corpus_internal/quality_gate_eval/eval_manifest.json` (`54` mẫu đọc từ đĩa)
- **Accuracy:** `100.00%` · **Difficult Recall (combined):** `100.00%` · **Difficult Recall (exact class):** `100.00%`
- **Độ trễ đầu-cuối CPU:** trung vị `49.37 ms`, p95 `106.37 ms`

## Chỉ số theo từng lớp

| Lớp | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| `READY_FLAT` | 1.0000 | 1.0000 | 1.0000 | 18 |
| `NEEDS_CLEANUP` | 1.0000 | 1.0000 | 1.0000 | 18 |
| `PORTRAIT_OR_PHOTO` | 1.0000 | 1.0000 | 1.0000 | 18 |

## Ma trận nhầm lẫn (hàng = thực tế, cột = dự đoán)

| Thực tế \ Dự đoán | `READY_FLAT` | `NEEDS_CLEANUP` | `PORTRAIT_OR_PHOTO` |
|---|---:|---:|---:|
| `READY_FLAT` | 18 | 0 | 0 |
| `NEEDS_CLEANUP` | 0 | 18 | 0 |
| `PORTRAIT_OR_PHOTO` | 0 | 0 | 18 |

import pymupdf
import numpy as np
from pathlib import Path

doc = pymupdf.open(r"report/CSC895_Project_Report.pdf")
print("pages", doc.page_count)
preview = Path("report/figures/_pdf_preview")
preview.mkdir(exist_ok=True)
for i, page in enumerate(doc):
    t = page.get_text()
    if "Spine length 10" in t or "Figure 6. Progression graph" in t:
        pix = page.get_pixmap(matrix=pymupdf.Matrix(1.1, 1.1))
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        white = ((arr[:, :, 0] > 248) & (arr[:, :, 1] > 248) & (arr[:, :, 2] > 248)).mean()
        pix.save(str(preview / f"reflow_{i + 1:02d}.png"))
        print(
            f"p{i + 1} white={white:.3f} "
            f"spine10={'Spine length 10' in t} "
            f"fig6={'Figure 6. Progression' in t}"
        )

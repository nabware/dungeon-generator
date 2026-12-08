# CSC 895 report (working draft)

The report lives in this folder so it can be edited and previewed in Cursor.

| File | Role |
| --- | --- |
| [CSC895_Project_Report.md](CSC895_Project_Report.md) | **Source of truth** (system-led draft). Open this and use Markdown preview. |
| [CSC895_Project_Report_pre_system_reframe.md](CSC895_Project_Report_pre_system_reframe.md) | Preserved pre-reframe architecture draft |
| `04_`…`08_*.md` | Earlier chapter sources (retained; evaluation numbers prefer the shared-space study) |
| [CSC895_Project_Report.html](CSC895_Project_Report.html) | Paged HTML render for layout / print checks |
| [CSC895_Project_Report.pdf](CSC895_Project_Report.pdf) | Printable PDF (regenerate via headless Edge/Chrome from the HTML) |
| `build_report_html.py` | Regenerates the HTML from the Markdown draft |
| `rebuild_publication_figures.py` | High-res separate maps (NN PNG) + vector graphs/charts (SVG/PDF) |
| `build_full_report_docx.py` | Builds `CSC895_Project_Report.docx` from the SFSU template |
| `build_evaluation_figures.py` | Clarified heatmap + copies shared-space evaluation figures |
| [context/](context/) | Local 895 paperwork (gitignored): PCE form, 899 petition, departmental proposal |
| `figures/` | Pipeline schematics, evaluation figures, and `examples/` map–graph panels |
| `figure_dat_pipeline.png` | Legacy DAT-path figure |
| `DAT_Implementation_Chapter.docx` | Word snapshot of an earlier DAT chapter |
| `build_dat_chapter.py` | Regenerates that Word snapshot from code |

Write new sections in the Markdown file. Before submission, copy finished chapters into the SFSU culminating-experience Word template.

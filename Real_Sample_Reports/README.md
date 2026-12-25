# MediScan AI – real-world sample inputs (5 pipelines)

Public, de-identified / lab-published sample data for testing the five MediScan AI pipelines.
**For demo and testing only – not for clinical use.** Credit the original sources in the project report.

## 01_Blood_Test (10) – real lab-issued sample / dummy reports
| File | Lab / source | Pages taken |
|---|---|---|
| BT01_DrLalPathLabs_CBC.pdf | Dr Lal PathLabs "DUMMY" sample report | CBC pages 1–2 |
| BT02_SterlingAccuris_CBC.pdf | Sterling Accuris Diagnostics public sample report | pages 1–2 |
| BT03_DrLalPathLabs_WM17S_CBC.pdf | Dr Lal PathLabs WM17S sample package | pages 6–7 |
| BT04_Pathkind_CBC.pdf | Pathkind Diagnostics sample (PL02) | pages 1–2 |
| BT05_DemoHospitalLab_CBC.pdf | LIS demo report ("Demo Patient", PK0016) | page 6 |
| BT06_Drlogy_CBC.pdf | Drlogy Pathology Lab sample CBC | full |
| BT07_Labsmart_CBC.jpg | Labsmart LIS sample letterhead CBC | full |
| BT08_Labcorp_CBC_CD4.pdf | Labcorp sample report 505271 | full |
| BT09_Gribbles_GeneralScreening.pdf | Gribbles Pathology (Innoquest) "DUMMY REPORT" | full |
| BT10_UMC_CBC_annotated.pdf | UMC "Complete Blood Count sample report" (annotated teaching sample) | full |

## 02_LFT (5) – real lab-issued sample / dummy reports
| File | Lab / source | Pages taken |
|---|---|---|
| LFT01_DrLalPathLabs_LFT.pdf | Dr Lal PathLabs sample (Liver & Kidney Panel) | page 3 |
| LFT02_DrLalPathLabs_WM17S_LFT.pdf | Dr Lal PathLabs WM17S sample | page 1 |
| LFT03_SterlingAccuris_LFT.pdf | Sterling Accuris sample (proteins, bilirubin, SGPT/SGOT) | pages 8, 11 |
| LFT04_Gribbles_LiverFunction.pdf | Gribbles/Innoquest dummy report – Liver Function section | page 4 |
| LFT05_DemoHospitalLab_LFT.pdf | LIS demo report – Liver Function Test | page 9 |

Only 5 genuine LFT samples could be pulled automatically. Extra official samples you can save manually:
- Labsmart LFT format: https://labsmartlis.com/pdf/pathology/lft-report-format.pdf
- Drlogy normal/abnormal LFT samples: https://www.drlogy.com/plus/lft-test-report-format
- PharmEasy/Thyrocare "View Sample Report" on https://pharmeasy.in/diagnostics/profile/liver-function-test-lft-254

Lab PDFs were collected from public GitHub mirrors (r0m4k/blood-test-explainer eval/data/real, Harsh-svg988/Blood-Report_Analyzer,
InshaSadaf/-Blood-Test-Report-Analyzer, senthamizht/lab-report-data-extraction). Pages were extracted unchanged with qpdf.

## 03_Ultrasound (10) – real B-mode liver ultrasound
Byra et al., "Transfer learning with deep CNN for liver steatosis assessment in ultrasound images", IJCARS 2018
(55 bariatric patients, fat % from liver biopsy). First frame per patient, original pixels, PNG.
Grades in file names use the standard steatosis scale: normal <5 %, mild 5–33 %, moderate 34–66 %, severe ≥67 %.
**Training images:** the ten US01–US10 images are from patients used to train the model (US02: validation), so they do not show
how it works on new patients. The model calls US04 (10 % fat) "normal". For a fair demo use `03_Ultrasound/test_patients/`.
Mirror used: Derson396/Diagnosis-of-Hepatic-Steatosis-on-Ultrasound-Exams (dataset_liver_bmodes_steatosis_assessment_IJCARS.mat).

### 03_Ultrasound/test_patients (9) – patients the model has never seen
First frame of each of the nine test patients (same dataset, original grey values stretched to 0–255).
| File | Label in the dataset | Model output |
|---|---|---|
| TEST_patient06_normal.png | normal | normal, 96 % |
| TEST_patient14_normal.png | normal | normal, 68 % (below the 70 % threshold) |
| TEST_patient20_fatty.png | fatty liver | fatty liver, 83 % |
| TEST_patient27_fatty.png | fatty liver | fatty liver, 92 % |
| TEST_patient32_fatty.png | fatty liver | fatty liver, 83 % |
| TEST_patient33_fatty.png | fatty liver | fatty liver, 57 % (below the threshold, good for showing an inconclusive result) |
| TEST_patient42_fatty.png | fatty liver | fatty liver, 84 % |
| TEST_patient44_fatty.png | fatty liver | fatty liver, 82 % |
| TEST_patient50_fatty.png | fatty liver | fatty liver, 87 % |

## 04_CT_Scan (10) – real contrast abdominal/liver CT, DICOM series in ZIP
- CT01: CHAOS challenge (Kavur et al., 2021) CT patient 1, original anonymised DICOM (mirror: woctezuma/playing-with-simpleitk).
- CT02–CT10: 3D-IRCADb-01 (IRCAD, Strasbourg) patients 1–9. Source volumes were NIfTI
  (mirror: rekalantar/CT_LiverSegmentation); converted to DICOM (Modality=CT, HU, original spacing) so the app can ingest them.
  Pixel values are unchanged; header tags are generated.
- Note: CT04 is ~52 MB; it needs MAX_UPLOAD_MB above 50 (the default is 120).

## 05_MRI_Scan (10) – real abdominal MRI, DICOM series in ZIP
CHAOS challenge MR T2-SPIR series, patients 1, 2, 3, 5, 8, 10, 13, 15, 19, 20 – original anonymised DICOM
(mirror: CloudedQuartz/pmcr-chaos-reproduction). CHAOS data is CC BY-SA 4.0 – cite Kavur et al., Medical Image Analysis 2021.

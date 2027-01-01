# Official source verification

The 15 reports cover FY2025 Q1, Q2 and Q3 for RBC, Scotiabank, TD, BMO and CIBC. Each includes consolidated results from the same FY2024 fiscal quarter. The copies were retrieved from the publishers on 2026-12-31 UTC. [The source manifest](../data/official-sources.json) records the official URLs, retrieval timestamps and verified SHA-256 digests. Ingestion rejects an updated file until the edition and its evidence zones are reviewed.

The [publisher edition check](../README.md#check-publisher-editions) compares bytes at those same URLs. A changed hash warrants review of the publisher edition, cited pages, table labels and quarterly values. Rerun the relevant evaluation cases before approving a new edition. An unavailable source leaves its publisher version unknown.

## Manually checked amounts

Amounts are in CAD millions. The links use physical PDF pages. CIBC labels its financial highlights as printed page 2 on physical PDF page 5 in all three editions.

| Bank | FY2025 quarter | Net income, FY2025 / FY2024 | Revenue, FY2025 / FY2024 | PDF page |
| --- | --- | ---: | ---: | --- |
| RBC | Q1 | 5,131 / 3,582 | 16,739 / 13,485 | [4](https://www.rbc.com/investor-relations/_assets-custom/pdf/2025q1_report.pdf#page=4) |
| RBC | Q2 | 4,390 / 3,950 | 15,672 / 14,154 | [4](https://www.rbc.com/investor-relations/_assets-custom/pdf/2025q2_report.pdf#page=4) |
| RBC | Q3 | 5,414 / 4,486 | 16,985 / 14,631 | [5](https://www.rbc.com/investor-relations/_assets-custom/pdf/2025q3_report.pdf#page=5) |
| Scotiabank | Q1 | 993 / 2,199 | 9,372 / 8,433 | [4](https://www.scotiabank.com/content/dam/scotiabank/corporate/quarterly-reports/2025/q1/Q125_Shareholders_Report-EN.pdf#page=4) |
| Scotiabank | Q2 | 2,032 / 2,092 | 9,080 / 8,347 | [4](https://www.scotiabank.com/content/dam/scotiabank/corporate/quarterly-reports/2025/q2/Q225_Shareholders_Report-EN.pdf#page=4) |
| Scotiabank | Q3 | 2,527 / 1,912 | 9,486 / 8,364 | [4](https://www.scotiabank.com/content/dam/scotiabank/corporate/quarterly-reports/2025/q3/Q325_Shareholders_Report-EN.pdf#page=4) |
| TD | Q1 | 2,793 / 2,824 | 14,049 / 13,714 | [9](https://www.td.com/content/dam/tdcom/canada/about-td/pdf/quarterly-results/2025/q1/2025-q1-reports-shareholders-en.pdf#page=9) |
| TD | Q2 | 11,129 / 2,564 | 22,937 / 13,819 | [10](https://www.td.com/content/dam/tdcom/canada/about-td/pdf/quarterly-results/2025/q2/2025-q2-reports-shareholders-en.pdf#page=10) |
| TD | Q3 | 3,336 / (181) | 15,297 / 14,176 | [9](https://www.td.com/content/dam/tdcom/canada/about-td/pdf/quarterly-results/2025/q3/q3-2025-report-to-shareholders-en.pdf#page=9) |
| BMO | Q1 | 2,138 / 1,292 | 9,266 / 7,672 | [43](https://www.bmo.com/ir/qtrinfo/1/2025-q1/Q125_ReportToShareholders.pdf#page=43) |
| BMO | Q2 | 1,962 / 1,866 | 8,679 / 7,974 | [44](https://www.bmo.com/ir/qtrinfo/1/2025-q2/Q225_ReportToShareholders.pdf#page=44) |
| BMO | Q3 | 2,330 / 1,865 | 8,988 / 8,192 | [47](https://www.bmo.com/ir/qtrinfo/1/2025-q3/Q325_ReportToShareholders.pdf#page=47) |
| CIBC | Q1 | 2,171 / 1,728 | 7,281 / 6,221 | [5](https://www.cibc.com/content/dam/cibc-public-assets/about-cibc/investor-relations/pdfs/quarterly-results/2025/q125report-en.pdf#page=5) |
| CIBC | Q2 | 2,007 / 1,749 | 7,022 / 6,164 | [5](https://www.cibc.com/content/dam/cibc-public-assets/about-cibc/investor-relations/pdfs/quarterly-results/2025/q225report-en.pdf#page=5) |
| CIBC | Q3 | 2,096 / 1,795 | 7,254 / 6,604 | [5](https://www.cibc.com/content/dam/cibc-public-assets/about-cibc/investor-relations/pdfs/quarterly-results/2025/q325report-en.pdf#page=5) |

The reviewed quarterly columns contain consolidated reported amounts for the matching quarter end dates. The parser excludes adjusted and common-shareholder-only rows, intervening quarter columns and year-to-date columns. The cited net income discussion pages for Q1, Q2 and Q3 respectively are 7, 8 and 8 for RBC, and 16, 18 and 18 for Scotiabank.

TD uses the reported operating results tables. Its net income discussion is on PDF pages 12, 1 and 12 for Q1, Q2 and Q3 respectively. The FY2025 Q3 comparison shows the change from a CAD 181 million loss to CAD 3,336 million in net income. The negative baseline suppresses the percentage. BMO uses the consolidated statements of income and cites PDF pages 11, 12 and 12 for discussion. CIBC uses the consolidated financial highlights. Its FY2024 Q2 amounts agree with the original highlights despite a later change to segment presentation. The index has no reviewed consolidated explanation for CIBC. [CIBC FY2024 Q2 highlights](https://www.cibc.com/content/dam/cibc-public-assets/about-cibc/investor-relations/pdfs/quarterly-results/2024/q224hlts-en.pdf)

## Local use

RBC's terms describe personal use with attribution. Scotiabank's terms describe personal use and restrict republication of substantial material. For this local portfolio workflow, PDFs remain in the ignored local directory and the official citation links open the publisher's copy. The public demonstration can use the self-authored fictional reports. [RBC Legal Terms of Use](https://www.rbc.com/legal/) · [Scotiabank Global Site Fine Print](https://www.scotiabank.com/global/en/global-site/fine-print.html)

TD describes personal use and limits redistribution. BMO and CIBC reserve rights in their website materials. The same local storage and publisher-link approach applies to all three reports. [TD Legal Notices](https://www.td.com/ca/en/about-td/customer-care/legal-notices-and-disclaimers) · [BMO Legal Information](https://www.bmo.com/en-ca/main/personal/legal/) · [CIBC Terms of Use](https://www.cibc.com/en/legal/agreements/terms-of-use-cibc.html)

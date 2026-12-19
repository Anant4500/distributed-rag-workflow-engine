# Review sheet: 60 questions

Dataset `524f74587ded`. **Final**, approved by the project owner on 2026-12-19. F1 to F7 are explained in [VALIDATION.md](VALIDATION.md);
every change is listed in [CHANGELOG.md](CHANGELOG.md).

## Exact terms

| ID | Split | Question | Expected passage | Check |
|---|---|---|---|---|
| X01 | tune | What does error E-207 mean? | [error-codes.txt](documents/error-codes.txt): "E-207 Cloud not reachable." | Supported |
| X02 (changed) | test | What does error E-112 indicate? | [error-codes.txt](documents/error-codes.txt): "E-112 Sensor drift." | Supported |
| X03 (changed) | tune | Which supplier has contract SA-1207? | [supplier-agreement-tasko.txt](documents/supplier-agreement-tasko.txt): "Tasko Electronics supplies humidity sensor modules for the HX-210 under contract number SA-1207." | Supported |
| X04 (changed) | test | Which contract number is listed in the Velmar agreement? | [supplier-agreement-velmar.txt](documents/supplier-agreement-velmar.txt): "under contract number SA-1180" | Supported |
| X05 (changed) | tune | Which vulnerability does the firmware release close? | [firmware-release-notes.txt](documents/firmware-release-notes.txt): "closes the vulnerability LFS-2025-08" | Supported; wording F2 |
| X06 | test | What is part number HM-33? | [hx210-manual.txt](documents/hx210-manual.txt): "replaceable module with part number HM-33" | Supported; short quote F4 |
| X07 (changed) | tune | Where should form CAL-7 be sent? | [hx200-manual.txt](documents/hx200-manual.txt): "Send it to our laboratory with form CAL-7" | Supported; note F3 |
| X08 | test | Which cost centre is CC-4471? | [expenses-policy.txt](documents/expenses-policy.txt): "for example CC-4471 for field service" | Supported |
| X09 | tune | Who is Ines Albrecht? | [incident-inc-2291.txt](documents/incident-inc-2291.txt): "The owner of these actions is Ines Albrecht" | Partly: only one role is stated, F5 |
| X10 (changed) | test | What can be reserved through the Roost app? | [office-handbook-leeds.txt](documents/office-handbook-leeds.txt): "Desks are not assigned. Reserve one in the Roost app" | Supported |
| X11 (changed) | tune | Which port should be allowed for outgoing traffic? | [error-codes.txt](documents/error-codes.txt): "Allow outgoing traffic to port 8883." | Supported |
| X12 | test | How many people fit into Pennine? | [office-handbook-leeds.txt](documents/office-handbook-leeds.txt): "The largest one, Pennine, seats 24 people" | Supported |
| X13 | tune | What is Keyhaven? | [information-security.txt](documents/information-security.txt): "Store them in the company password manager, Keyhaven." | Supported |
| X14 (changed) | test | What type of battery powers the HX-200? | [hx200-manual.txt](documents/hx200-manual.txt): "runs on one CR2477 coin cell" | Supported |

## Paraphrases

| ID | Split | Question | Expected passage | Check |
|---|---|---|---|---|
| P01 | tune | Can I take a few months off without salary to travel the world? | [leave-policy-uk.txt](documents/leave-policy-uk.txt): "employees may request an unpaid break of one to six months" | Supported; UK only |
| P02 | test | I lost my mobile. How do I get into my account? | [information-security.txt](documents/information-security.txt): "the service desk can issue a temporary code that is valid for eight hours" | Supported |
| P03 | tune | Will the company pay for my screen at home? | [expenses-policy.txt](documents/expenses-policy.txt): "Larkfield contributes up to 300 pounds once every three years" | Supported |
| P04 | test | How long do I have to hand in my receipts after buying something? | [expenses-policy.txt](documents/expenses-policy.txt): "Submit expense claims in the Ledgerly app within 45 days of the purchase." | Supported |
| P05 (changed) | tune | How quickly must I report a stolen company laptop? | [information-security.txt](documents/information-security.txt): "Report theft or loss to the service desk within one hour" | Supported |
| P06 | test | Do I get money if a friend of mine joins the company? | [onboarding-guide.txt](documents/onboarding-guide.txt): "you receive a bonus of 1,500 pounds" | Supported |
| P07 | tune | Where should everybody gather when there is a fire? | [office-handbook-leeds.txt](documents/office-handbook-leeds.txt): "go to the meeting point at the north end of the car park" | Supported |
| P08 | test | Why did nobody spot the outage sooner? | [incident-inc-2291.txt](documents/incident-inc-2291.txt): "Monitoring checked whether the broker was running, but not how many devices were connected." | Supported |
| P09 | tune | Can I send a product back because I changed my mind? | [warranty-and-returns.txt](documents/warranty-and-returns.txt): "Unused products in their original packaging can be sent back within 30 days" | Supported |
| P10 | test | Am I allowed to paste customer data into a chatbot? | [information-security.txt](documents/information-security.txt): "Generative AI tools may be used with public information only." | Supported by inference, F5 |
| P11 (changed) | tune | Does the company cover English or German language classes? | [onboarding-guide.txt](documents/onboarding-guide.txt): "Language classes in English and German are free of charge" | Supported |
| P12 (changed) | test | What charging facilities are available for electric cars at the Leeds office? | [office-handbook-leeds.txt](documents/office-handbook-leeds.txt): "four of them with chargers for electric cars" | Supported |
| P13 | tune | Who reads the measurements on my logger when I send it in for repair? | [warranty-and-returns.txt](documents/warranty-and-returns.txt): "Our engineers see the readings only as far as necessary for the repair." | Supported |
| P14 (changed) | test | When is premium economy permitted for business travel? | [expenses-policy.txt](documents/expenses-policy.txt): "Premium economy is allowed when a single flight is longer than seven hours." | Supported |
| P15 | tune | Do I get paid for extra hours in the evening? | [onboarding-guide.txt](documents/onboarding-guide.txt): "Overtime must be agreed beforehand and is compensated with time off, not with money." | Supported |
| P16 | test | What harm did the cloud failure cause to patients' medicines? | [incident-inc-2291.txt](documents/incident-inc-2291.txt): "Three pharmacies had to discard vaccines" | Supported |

## Look-alike documents

| ID | Split | Question | Expected passage | Check |
|---|---|---|---|---|
| L01 | tune | How many days of annual leave do employees in Germany get? | [leave-policy-germany.txt](documents/leave-policy-germany.txt): "Full-time employees receive 30 days of annual leave" | Supported |
| L02 | test | How many days of annual leave do employees in the United Kingdom get? | [leave-policy-uk.txt](documents/leave-policy-uk.txt): "Full-time employees receive 25 days of annual leave" | Supported |
| L03 | tune | Until when must UK staff use the days they carried over? | [leave-policy-uk.txt](documents/leave-policy-uk.txt): "They must be taken before 31 March" | Supported |
| L04 | test | From which day of illness do German employees need a medical certificate? | [leave-policy-germany.txt](documents/leave-policy-germany.txt): "A medical certificate is required from the fourth calendar day." | Supported; F6 |
| L05 | tune | How often does the HX-210 need calibration? | [hx210-manual.txt](documents/hx210-manual.txt): "The HX-210 should be calibrated every 24 months." | Supported |
| L06 | test | How often does the HX-200 need calibration? | [hx200-manual.txt](documents/hx200-manual.txt): "The HX-200 should be calibrated every 12 months." | Supported |
| L07 | tune | How do I reset the HX-200 to factory settings? | [hx200-manual.txt](documents/hx200-manual.txt): "Hold the side button for 20 seconds until the red light stays on." | Supported; F6 |
| L08 | test | How do I reset the HX-210 to factory settings? | [hx210-manual.txt](documents/hx210-manual.txt): "Choose Settings, then System, then Erase device" | Supported; F6 |
| L09 | tune | When are invoices from Velmar Plastics due? | [supplier-agreement-velmar.txt](documents/supplier-agreement-velmar.txt): "Invoices are due within 60 days." | Supported |
| L10 | test | When are invoices from Tasko Electronics due? | [supplier-agreement-tasko.txt](documents/supplier-agreement-tasko.txt): "Invoices are due within 30 days." | Supported |
| L11 | tune | What share of a Tasko delivery may be faulty? | [supplier-agreement-tasko.txt](documents/supplier-agreement-tasko.txt): "No more than 0.1 percent of a delivery may be faulty." | Supported |
| L12 | test | What is the liability limit in the Velmar agreement? | [supplier-agreement-velmar.txt](documents/supplier-agreement-velmar.txt): "limited to 250,000 pounds per year" | Supported |

## Two passages needed

| ID | Split | Question | Expected passage | Check |
|---|---|---|---|---|
| M01 (changed) | tune | Compare the temperature measuring range of the HX-200 and the HX-210. | [hx200-manual.txt](documents/hx200-manual.txt): "measures from -40 to 70 degrees Celsius"<br>[hx210-manual.txt](documents/hx210-manual.txt): "measures from -20 to 60 degrees Celsius" | Supported; F1 resolved |
| M02 | test | How long is the default alarm delay on the HX-200 and on the HX-210? | [hx200-manual.txt](documents/hx200-manual.txt): "which is 15 minutes by default"<br>[hx210-manual.txt](documents/hx210-manual.txt): "which is 5 minutes by default" | Supported |
| M03 | tune | How many paid days for a bereavement do staff get in the UK and in Germany? | [leave-policy-uk.txt](documents/leave-policy-uk.txt): "Five paid days are available after the death of a close relative"<br>[leave-policy-germany.txt](documents/leave-policy-germany.txt): "Three paid days are available after the death of a close relative." | Supported; F6 |
| M04 | test | Which laws govern the agreements with Velmar and Tasko? | [supplier-agreement-velmar.txt](documents/supplier-agreement-velmar.txt): "governed by the law of England and Wales"<br>[supplier-agreement-tasko.txt](documents/supplier-agreement-tasko.txt): "governed by German law" | Supported; F6 |
| M05 | tune | My HX-210 says the certificate has expired. What fixes this, and how do I install an update? | [error-codes.txt](documents/error-codes.txt): "Install the latest firmware, which contains a new certificate."<br>[firmware-release-notes.txt](documents/firmware-release-notes.txt): "Make a backup of the readings, connect the HX-200 by cable or the HX-210 to Wi-Fi, and choose Update." | Supported; more passages help, F7 |
| M06 | test | What happens to late deliveries from Velmar and from Tasko? | [supplier-agreement-velmar.txt](documents/supplier-agreement-velmar.txt): "Larkfield may deduct 2 percent of the value of the order"<br>[supplier-agreement-tasko.txt](documents/supplier-agreement-tasko.txt): "Larkfield may deduct 1 percent of the value of the order" | Supported |

## No answer in the documents

| ID | Split | Question | Closest text in the documents |
|---|---|---|---|
| U01 | tune | How many days of annual leave do employees in France get? | Leave rules exist only for the UK and Germany. "French" appears only as a menu language. |
| U02 | test | What does error E-402 mean? | Codes run from E-101 to E-900; E-402 is not among them. |
| U03 | tune | What is the battery life of the HX-300? | Only the HX-200 and HX-210 appear. |
| U04 | test | How much does an HX-200 cost? | Nearest: 2.35/2.80 pounds is what Larkfield pays for a *housing*; 60 pounds is a repair diagnosis. |
| U05 | tune | Can I bring my dog to the Leeds office? | No mention of dogs, pets or animals. |
| U06 | test | How much does Larkfield contribute to the pension of its employees? | Nearest: contributions pause during a sabbatical. No amount is given. |
| U07 | tune | Who is the chief executive of Larkfield Instruments? | No chief executive is mentioned. The only named person is Ines Albrecht. |
| U08 | test | What caused the cloud outage in May 2026? | The only outage described is on 11 March 2026. |
| U09 | tune | Which supplier makes the displays of the HX-210? | Named suppliers provide housings and humidity sensors, not displays. |
| U10 | test | What is the capital of Australia? | Not mentioned. |
| U11 | tune | How do I bake sourdough bread? | Not mentioned. |
| U12 | test | Who won the football World Cup in 2018? | Not mentioned. |

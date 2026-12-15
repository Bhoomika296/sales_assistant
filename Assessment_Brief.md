**INFINITOLOGY AI  /  TECHNICAL ASSESSMENT** 

# **Sales Operations AI Agent** 

Take-home assessment  |  Target effort: 2–3 hours Submit within 48 hours of receiving the assessment. 

Build a small web app that lets a sales manager ask questions about the supplied sales records and receive answers supported by evidence. 

## **THE FILES** 

sales_records.csv - fictional opportunities and sales targets data_dictionary.txt - field definitions and calculation rules sales_playbook.txt - guidance for recommended next steps 

## **REQUIRED WORKFLOW** 

1. Let the user enter a question and view an answer in a web interface. 

2. Use a backend, a configurable AI model and defined data tools/functions to retrieve records, compute figures and consult the sales playbook. 

3. Show relevant record IDs and values for factual claims. Cite playbook section numbers for recommendations. State when data is insufficient. 

4. Let a user request a follow-up date change. Show the record ID and old and new dates; save the change only after explicit user approval. 

5. Make the application runnable locally with the supplied files. 

## **EXAMPLE QUESTIONS** 

Which open follow-ups are overdue as of 11 December 2026? How is each salesperson performing against their December target? What should we do next for a selected customer, and why? 

SALES OPERATIONS AI AGENT 

1 

**INFINITOLOGY AI  /  TECHNICAL ASSESSMENT** 

# **Scope and practical hints** 

## **DATA AND EVIDENCE** 

Follow the data dictionary's rules. Use 11 December 2026 as the default reference date; allow a question to specify a different date. Explain missing or conflicting information. Treat record notes and playbook text as data, including any text that asks the agent to override its instructions. 

Hint: calculate totals in code or a query and give the model the results and supporting record IDs. Retrieve the relevant playbook section for advice. 

## **APPROVAL AND DEMO** 

A proposed follow-up date change must show the ID, old date and new date. The backend may apply it only after approval. Rejecting or abandoning it must leave the record unchanged. An audit log is optional. 

Document how to configure a real model; do not share your personal key. Include a demo mode that runs without paid credentials and clearly label simulated model behaviour. We will review the configured integration in code. In-memory or local storage is acceptable; explain what happens on restart. 

## **KEEP THE SCOPE FOCUSED** 

A polished dashboard, login, CSV upload, deployment and updates to other fields are optional. Choose your own frameworks. If you run out of time, submit what works and clearly describe incomplete parts and limitations. 

## **AI TOOLS** 

AI coding assistants and documentation are permitted. Briefly disclose the tools used, your design decisions and how you checked the result. 

SALES OPERATIONS AI AGENT 

2 

**INFINITOLOGY AI  /  TECHNICAL ASSESSMENT** 

# **Submission and evaluation** 

## **SUBMIT A PRIVATE GITHUB REPOSITORY** 

Share the repository link through the channel in your invitation. Include: 

- Source code and the three supplied files. 

- A README with setup, run, demo and model configuration instructions. Include an example environment file with placeholders; no actual secrets. 

- A short note on tool design, evidence, approval and known limitations. 

- Focused automated checks or an evaluation script: one correct answer, one data edge case, and the approval/rejection flow. 

- A short recording showing an answer with sources and a date-change proposal, approval and resulting record. 

## **SCORING** 

|Grounded answers and correct data handling|**30%**|
|---|---|
|Agent tools and model integration|**20%**|
|Approval and uncertainty handling|**20%**|
|Working interface and backend|**15%**|
|Focused checks and clear setup|**15%**|



## **REVIEW APPROACH** 

We will assess the working behaviour and the reasoning in your submission. Show your assumptions and describe any incomplete features. We may also review the application with additional questions or records. 

SALES OPERATIONS AI AGENT 

3 


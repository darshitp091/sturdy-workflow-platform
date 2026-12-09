# Phase 0: Customer Validation

## Validation timing

Per the latest project direction, customer validation will follow a proper platform launch; it is not a prerequisite for implementation. Use this plan after launch to validate the product and pricing with evidence.

**Status:** Deferred until after launch. No interview findings have been recorded yet.

## Participants

Recruit across the specification's intended customer groups:

- Agencies running automations for clients.
- SaaS operations teams responsible for production workflows.
- Automation freelancers maintaining customer or business-critical workflows.

Prioritize people who can describe a recent incident or who influence the tool or budget decision. Record each participant's segment and role without collecting unnecessary personal or client data.

## Interview outline (about 30 minutes)

Ask about the participant's experience before describing the proposed product. Invite concrete examples and avoid suggesting that a problem should have occurred.

### Current work and incidents

1. What workflows or automations do you own or operate, and how important are they to the business?
2. Which tools and services are involved? How are failures noticed and handled?
3. Tell me about the most recent automation failure or production issue. What happened, what was its impact, and how was it resolved?
4. How often do issues like that occur? What time, money, or customer impact did they cause?
5. What dataset sizes and execution volumes do you handle? Have scale or memory limits caused problems?
6. How do you currently debug failed steps, replay runs, manage versions, and protect credentials or customer data?
7. What workarounds, additional services, or internal effort do you use to make the current setup production-ready?
8. What would cause you to change tools, and who would be involved in that decision?

### Concept check (only after the questions above)

Briefly describe the proposed platform as a production-focused workflow automation product with streaming execution, isolated runs, integrated production operations, and replayable debugging. Ask:

- Which, if any, of those capabilities would address a problem you have actually experienced?
- What would be most valuable, and what is missing or unconvincing?
- What evidence would you need before trusting it with a production workflow?

### Willingness to pay

The specification lists Standard at $99/month and Pro at $199/month. Present these as proposed prices, not as a finalized offer. Ask which capabilities and limits matter, who controls the budget, what they pay or spend today, and whether they would take a concrete next step at the relevant price. Record the participant's exact reasoning and any conditions; distinguish actual buying intent and evidence from a hypothetical statement that the product sounds useful.

## Notes and evidence tracker

Use one entry per participant. Keep notes factual and anonymized; do not include credentials, workflow payloads, or identifiable client data. Obtain permission before recording any interview.

| # | Segment / role | Recent problem and impact | Current workaround / cost | Relevant capability | Price reaction and evidence | Follow-up |
| --- | --- | --- | --- | --- | --- | --- |
| 1 |  |  |  |  |  |  |
| 2 |  |  |  |  |  |  |
| 3 |  |  |  |  |  |  |

Duplicate rows as needed, up to 20 participants. Do not invent a numeric willingness-to-pay threshold: the specification requires validation but does not define a pass percentage. Summarize the evidence and any proposed pass criterion for review before treating Phase 0 as complete.

## Decisions already provided

- Validate customers after launch; this does not block implementation.
- Use per-execution container isolation and a restricted interpreter for the Code node.
- Cap trial usage rather than require a payment card; the exact cap remains to be decided before billing work.
- Retain paused trial data for 30 days.
- Plan for SOC 2 and GDPR.
- Include the Electron wrapper for launch, in its roadmap phase.
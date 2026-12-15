# Human approval of adjustments

[Español (step-by-step guide)](approval-flow.es.md)

The MCP server only **proposes**: `propose_adjustment` validates a fix and returns it `PENDING_APPROVAL`. A person approves it in Power Platform, and Dataverse keeps the audit trail.

```
User ─► Agent ─► propose_adjustment (MCP, read-only)
          └─► agent flow "Request adjustment approval"
                 ├─ Dataverse: add row (PENDING_APPROVAL)
                 ├─ Respond to the agent  (before the approval: the agent waits ~100 s at most)
                 ├─ Approvals: Start and wait for an approval (Approve/Reject, first to respond)
                 └─ Dataverse: update row (APPROVED / REJECTED, decided by, comments, date)
User: "status?" ─► Agent ─► agent flow "Check adjustment approval" ─► Dataverse: list rows
```

Why it is split this way: the server stays a read-only WMS. Approval is a business decision, so it lives where approvals are audited (Approvals) and the record lives in Dataverse with role-based security.

## Dataverse table `Adjustment Approval` (solution *Inventory Investigator*, publisher prefix `fcr`)

| Column | Logical name | Type |
|---|---|---|
| Proposal ID (primary) | `fcr_proposalid` | Text |
| SKU | `fcr_sku` | Text |
| Root cause | `fcr_rootcause` | Text |
| Approver role | `fcr_approverrole` | Text |
| Net units | `fcr_netunits` | Whole number |
| Net value | `fcr_netvalue` | Decimal |
| Explanation, Evidence, Lines | `fcr_explanation`, `fcr_evidence`, `fcr_lines` | Multiline text |
| Status | `fcr_status` | Text: PENDING_APPROVAL, APPROVED, REJECTED |
| Decided by | `fcr_decidedby` | Text |
| Decision comments | `fcr_decisioncomments` | Multiline text |
| Decided on | `fcr_decidedon` | Date and time |

## Agent flow 1: Request adjustment approval

Inputs: `ProposalId`, `Sku`, `RootCause`, `ApproverRole`, `Explanation`, `Evidence`, `Lines` (text), `NetUnits`, `NetValue` (number).

1. Dataverse **Add a new row**, Status = `PENDING_APPROVAL`.
2. **Respond to the agent**: `Status` = `PENDING_APPROVAL`, `Message`.
3. Approvals **Start and wait for an approval**, `Approve/Reject - First to respond`, assigned to the approver.
4. Dataverse **Update a row** (row ID from step 1):
   - Status `if(equals(outputs('Start_and_wait_for_an_approval')?['body/outcome'],'Approve'),'APPROVED','REJECTED')`
   - Decided by `first(outputs('Start_and_wait_for_an_approval')?['body/responses'])?['responder/displayName']`
   - Comments `coalesce(first(outputs('Start_and_wait_for_an_approval')?['body/responses'])?['comments'],'')`
   - Decided on `outputs('Start_and_wait_for_an_approval')?['body/completionDate']`

## Agent flow 2: Check adjustment approval

Input `ProposalId`. Dataverse **List rows**, filter `fcr_proposalid eq '<ProposalId>'`, row count 1. Respond with `Status` (or `NOT_FOUND`), `DecidedBy`, `DecidedOn`, `Comments` via `coalesce(first(outputs('List_rows')?['body/value'])?['fcr_status'],'NOT_FOUND')` and so on.

## Agent rules

In [copilot-studio/agent-instructions.md](../copilot-studio/agent-instructions.md): send only a `PENDING_APPROVAL` proposal, only after the user says yes, never twice; never say an adjustment was approved unless *Check adjustment approval* returns `APPROVED`.

## End-to-end test

`Investigate SKU-5001` → `Propose the adjustment` (−50, warehouse supervisor) → `Yes, send it` → approve in Teams / Outlook / Power Automate *Approvals* → `What is the status of PROP-…?` → `APPROVED` with name, date and comment. Repeat with SKU-2010 and reject it.

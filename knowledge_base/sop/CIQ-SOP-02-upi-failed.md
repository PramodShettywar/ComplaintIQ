---
id: CIQ-SOP-02
title: UPI failed or pending transaction handling (synthetic)
authority: INTERNAL_SYNTHETIC
status: approved
version: "1.0"
effective_from: 2025-01-01
source_url: internal://sop/CIQ-SOP-02
categories: [UPI Payments]
---
## Verify the UPI transaction
Collect the UTR or RRN, the date, the amount, the UPI app and the beneficiary UPI ID. Check the transaction status in the UPI switch log and in core banking. Record whether the status is success, failed, pending or deemed approved.

## Debited but not credited
If the switch status is failed and the debit is not reversed, raise a reversal request with reconciliation. If the status is deemed approved, raise a dispute with the beneficiary bank through the payment network dispute system. Tell the customer the dispute reference.

## Refund delayed
For merchant refunds, ask for the merchant refund reference and match it with the inward credit file. If no refund file entry exists, direct the query to the acquiring bank through the dispute system. Check whether compensation is due under the applicable RBI turnaround-time rule and send that question to an authorised officer.

## Declines and registration failures
Check issuer switch health, transaction limits, UPI PIN status, debit card status and device binding. If several customers report declines in the same hour, open an incident with Digital Payments Ops.

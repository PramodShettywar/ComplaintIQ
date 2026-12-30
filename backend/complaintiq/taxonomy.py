"""Complaint taxonomy: 12 categories and their issues.

base_severity (0-30) feeds the priority engine. `causes` are HYPOTHESES for investigators,
never confirmed root causes. `queue` is the owning team in the synthetic operating model.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Issue:
    name: str
    severity: int
    causes: tuple[str, ...]


TAXONOMY: dict[str, dict] = {
    "UPI Payments": {"queue": "Digital Payments Ops", "issues": [
        Issue("UPI debited but beneficiary not credited", 20, ("Beneficiary bank timeout or deemed-approved transactions", "Delayed reconciliation with the payment network")),
        Issue("UPI refund delayed", 16, ("Auto-reversal batch not triggered", "Merchant refund file not received")),
        Issue("UPI transaction declined", 8, ("Issuer switch capacity or downtime", "Risk-rule false positives")),
        Issue("UPI PIN or registration failure", 7, ("SMS binding or OTP delivery failure", "Device-change workflow defect")),
    ]},
    "Fund Transfers": {"queue": "Payments Back Office", "issues": [
        Issue("NEFT or RTGS credit delayed", 18, ("Outward batch held for validation", "Beneficiary bank return not processed")),
        Issue("IMPS failed but amount debited", 20, ("Network timeout without automatic reversal", "Reconciliation break between switch and core banking")),
        Issue("Transfer sent to wrong account", 18, ("Beneficiary name not validated on screen", "Customer entry error with a slow recall process")),
        Issue("Beneficiary addition failure", 6, ("OTP or cooling-period configuration", "IFSC master not refreshed")),
    ]},
    "Unauthorised Transactions": {"queue": "Fraud Risk Management", "issues": [
        Issue("Unauthorised UPI or online debit", 30, ("Credential or device compromise", "Collect-request or remote-access social engineering")),
        Issue("Unauthorised card transaction", 30, ("Card-not-present data compromise", "International usage control not enforced")),
        Issue("Phishing or OTP fraud", 30, ("Impersonation campaign targeting customers", "Weak anomaly detection on new payees")),
        Issue("Account takeover or SIM swap", 30, ("SIM re-issue without a cooling period", "Contact-detail change controls bypassed")),
    ]},
    "Credit Cards": {"queue": "Card Operations", "issues": [
        Issue("Incorrect credit card billing", 14, ("Merchant duplicate presentment", "EMI conversion posting error")),
        Issue("Credit card closure delayed", 12, ("Closure requests stuck in the retention queue", "Residual balance blocks closure")),
        Issue("Credit card rewards or cashback missing", 5, ("Merchant category code excluded in error", "Campaign configuration defect")),
        Issue("Credit card delivery or activation issue", 7, ("Courier or address-quality failure", "Activation service defect")),
    ]},
    "Debit Cards": {"queue": "Card Operations", "issues": [
        Issue("Debit card declined at merchant", 9, ("Usage-channel flag disabled", "Switch or terminal connectivity")),
        Issue("Debit card blocked or not working", 11, ("Automatic risk block without notification", "Chip or PIN counter sync failure")),
        Issue("Debit card replacement delayed", 8, ("Card stock or personalisation backlog", "Address mismatch in core banking")),
    ]},
    "Loans": {"queue": "Loan Servicing", "issues": [
        Issue("Loan disbursement delayed", 14, ("Documentation or legal verification backlog", "Failed credit to the disbursal account")),
        Issue("EMI deducted twice or incorrectly", 18, ("Mandate presented twice", "Repayment schedule not updated after part payment")),
        Issue("Loan closure or NOC not issued", 15, ("Collateral documents held at a central repository", "Closure workflow not triggered")),
        Issue("Loan interest or foreclosure charge dispute", 13, ("Rate reset not communicated", "Charge master mismatch with the sanction letter")),
        Issue("Loan recovery agent harassment", 24, ("Outsourced agency conduct breach", "Payment not updated in the collections system")),
    ]},
    "Account Opening & KYC": {"queue": "KYC & Onboarding", "issues": [
        Issue("KYC update pending", 11, ("Central KYC processing backlog", "Uploaded documents not linked to the customer record")),
        Issue("Account frozen due to KYC", 22, ("Bulk freeze run before updates were posted", "Notices sent to an old address")),
        Issue("Account opening delayed", 8, ("Video KYC agent shortage", "Name mismatch between identity documents")),
        Issue("KYC document rejected", 9, ("Image quality or OCR rule too strict", "Inconsistent branch interpretation")),
    ]},
    "Net & Mobile Banking": {"queue": "Digital Channels Support", "issues": [
        Issue("Mobile app crash or login failure", 10, ("Regression in the latest app release", "Device-compatibility gap")),
        Issue("Net banking outage", 13, ("Unplanned infrastructure outage", "Release or maintenance overrun")),
        Issue("OTP not received", 9, ("SMS aggregator delay", "Outdated mobile number mapping")),
        Issue("Digital profile or password reset issue", 7, ("Reset workflow defect", "Customer ID mapping error")),
    ]},
    "ATM Services": {"queue": "ATM Channel Management", "issues": [
        Issue("ATM cash not dispensed but debited", 21, ("Dispenser fault with reversal not triggered", "Cash reconciliation delay at the ATM vendor")),
        Issue("ATM partial cash dispensed", 20, ("Note-jam or counting fault", "Electronic journal mismatch")),
        Issue("ATM card captured or out of service", 8, ("Preventive maintenance gap", "Cash replenishment delay")),
    ]},
    "Charges & Fees": {"queue": "Pricing & Fee Governance", "issues": [
        Issue("Minimum balance penalty dispute", 8, ("Account variant mapped wrongly", "Average balance calculation or notice gap")),
        Issue("Undisclosed service charge", 11, ("Charge introduced without effective notice", "Value-added service enrolled without clear consent")),
        Issue("Incorrect fee debited", 11, ("Charge master configuration error", "Waiver not applied")),
    ]},
    "Customer Service": {"queue": "Service Quality", "issues": [
        Issue("Complaint not resolved or ignored", 14, ("Tickets closed without resolution", "Ownership gap between teams")),
        Issue("Rude or unhelpful staff", 9, ("Training or staffing gap", "Incentives favour call closure over resolution")),
        Issue("Call centre unreachable", 7, ("Under-staffing at peak hours", "IVR routing defect")),
    ]},
    "Insurance & Disputes": {"queue": "Bancassurance & Disputes", "issues": [
        Issue("Insurance mis-sold with bank product", 16, ("Bundled selling pressure", "Consent not captured clearly")),
        Issue("Insurance claim or premium dispute", 14, ("Premium remittance not reconciled with insurer", "Document hand-off gap with insurer")),
        Issue("Insurance cancellation refund pending", 12, ("Cancellation request not forwarded in time", "Refund posting delay")),
    ]},
}

CATEGORIES = list(TAXONOMY)
ISSUES = {i.name: (cat, i) for cat, v in TAXONOMY.items() for i in v["issues"]}
MONEY_MISSING_ISSUES = {
    "UPI debited but beneficiary not credited", "UPI refund delayed", "NEFT or RTGS credit delayed",
    "IMPS failed but amount debited", "Transfer sent to wrong account", "ATM cash not dispensed but debited",
    "ATM partial cash dispensed", "EMI deducted twice or incorrectly", "Insurance cancellation refund pending",
}


def issue_category(issue: str) -> str:
    return ISSUES[issue][0]


def issue_severity(issue: str | None) -> int:
    return ISSUES[issue][1].severity if issue in ISSUES else 8


def owning_queue(category: str) -> str:
    return TAXONOMY.get(category, {}).get("queue", "Service Quality")

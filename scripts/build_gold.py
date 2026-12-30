"""Builds tests/gold_complaints.json: 48 hand-written complaints with expected labels.
Wording was written separately from the generator templates. priorities = acceptable set, not a single answer."""
import json
from pathlib import Path

C, H, M, L = "Critical", "High", "Medium", "Low"
G = [
("Yesterday evening I paid 2,450 rupees to a petrol pump using PhonePe. The pump attendant's machine never beeped so I had to pay again in cash. My passbook shows the first payment has left my account.", "UPI debited but beneficiary not credited", "neutral", [M,H]),
("Sent Rs 18,000 to my sister on Google Pay for her fees. App says completed, she has checked with her bank and there is nothing. Tomorrow is the last date at her college!", "UPI debited but beneficiary not credited", "negative", [M,H]),
("It has been three weeks since a UPI payment of ₹3,999 to an online store failed. Store says ask your bank for the refund. Bank says ask the store. I'm fed up.", "UPI refund delayed", "negative", [M,H]),
("Train ticket booking by UPI failed on 12 December and I still have not got my refund of Rs 1,860.", "UPI refund delayed", "neutral", [M,H]),
("Every time I scan a QR code I get 'issuer bank not available'. Other bank's UPI on the same phone works fine.", "UPI transaction declined", "neutral", [L,M]),
("I bought a new handset last week and now I can't get UPI registered on it. It keeps failing at the SMS step.", "UPI PIN or registration failure", "neutral", [L,M]),
("NEFT of Rs 2,75,000 to my contractor was sent on Monday. It is Thursday and he has not been credited. Work at my house has stopped.", "NEFT or RTGS credit delayed", "neutral", [M,H]),
("Our firm sent an RTGS of 12 lakh to a vendor and their bank has no trace of it. Please share the status with UTR.", "NEFT or RTGS credit delayed", "neutral", [M,H]),
("IMPS to my son's hostel account gave an error message but 9,500 has been taken out of my balance. No reversal so far.", "IMPS failed but amount debited", "neutral", [M,H]),
("I typed the last digit of the account number wrong and Rs 40,000 has gone to some stranger. Kindly help me get it back.", "Transfer sent to wrong account", "neutral", [M,H]),
("Trying to add my landlord as a payee since two days, the site gives invalid IFSC although I copied it from his cheque.", "Beneficiary addition failure", "neutral", [L,M]),
("At 2 am there were four UPI debits totalling Rs 96,000 from my savings account. I was asleep. I never shared any PIN. Block my account immediately!", "Unauthorised UPI or online debit", "negative", [C]),
("Rs 499 has been debited online towards some gaming site. I don't play games and did not authorise this.", "Unauthorised UPI or online debit", "neutral", [C,H]),
("My debit card is in my purse, but someone has swiped 62,300 at a jewellery shop in Dubai. I have never been out of India.", "Unauthorised card transaction", "negative", [C]),
("There is a credit card transaction of USD 210 on a foreign website that I have not made. No OTP came to me.", "Unauthorised card transaction", "neutral", [C,H]),
("A man called saying he is from the bank's KYC cell and my account will be closed. I read out the OTP and lost 1,20,000. I am a widow and this was all my savings.", "Phishing or OTP fraud", "negative", [C]),
("I searched for the bank helpline on the internet, the person who answered made me download AnyDesk and Rs 35,000 got transferred.", "Phishing or OTP fraud", "negative", [C]),
("My mobile went out of network on Saturday. On Sunday I learnt that a duplicate SIM was taken in my name and Rs 4 lakh was moved out of my account.", "Account takeover or SIM swap", "negative", [C]),
("The same grocery bill of 3,275 has been posted two times in my credit card statement for November.", "Incorrect credit card billing", "neutral", [L,M,H]),
("I cleared my full card outstanding on the 3rd and even then you have levied interest and late payment fee. This is ridiculous.", "Incorrect credit card billing", "negative", [M,H]),
("I have asked for my credit card to be cancelled on four separate calls. It is still open and now you billed me the annual fee.", "Credit card closure delayed", "negative", [M,H]),
("The 10% cashback offer on my credit card for the Diwali sale has not been posted. Could you please check?", "Credit card rewards or cashback missing", "neutral", [L,M]),
("Courier company says my new credit card was undelivered and sent back. Nobody contacted me. Please send it again.", "Credit card delivery or activation issue", "neutral", [L,M]),
("Embarrassing moment today at the supermarket, my debit card was declined twice even with 30,000 in the account.", "Debit card declined at merchant", "negative", [L,M]),
("My ATM card has been blocked by the bank and I got no message about it. I need it unblocked.", "Debit card blocked or not working", "neutral", [L,M]),
("My debit card expired in October. I was told a new one will come by post but nothing has arrived till now.", "Debit card replacement delayed", "neutral", [L,M]),
("Home loan was sanctioned on 5 November, builder's demand letter submitted, still the bank has not released the payment. Builder is charging me interest for delay.", "Loan disbursement delayed", "negative", [M,H]),
("This month two instalments of 14,850 each were taken for my car loan. I have only one loan. Please return the extra one.", "EMI deducted twice or incorrectly", "neutral", [M,H]),
("I finished paying my housing loan in August. Till today the branch has not handed over my original property documents.", "Loan closure or NOC not issued", "neutral", [M,H]),
("My floating rate home loan has gone from 8.4 to 9.6 percent and nobody informed me about the reset.", "Loan interest or foreclosure charge dispute", "neutral", [L,M]),
("Collection agents came to my office and shouted at me in front of my manager because of one missed EMI. They also phone my mother daily and threaten her.", "Loan recovery agent harassment", "negative", [H,C]),
("I handed over my Aadhaar and PAN copies at the branch a month ago, but every login still asks me to update KYC.", "KYC update pending", "neutral", [L,M]),
("Without any warning my salary account has been put on hold for KYC. I can't withdraw money for my daughter's hospital bill.", "Account frozen due to KYC", "negative", [H,C]),
("I completed the video KYC for a new savings account two weeks ago. No account number, no email, nothing.", "Account opening delayed", "neutral", [L,M]),
("Branch officer returned my KYC form saying signature and Aadhaar address do not match, but did not tell me what to submit instead.", "KYC document rejected", "neutral", [L,M]),
("After yesterday's update your mobile app closes as soon as I enter my MPIN. I use Android 14.", "Mobile app crash or login failure", "neutral", [L,M]),
("Net banking has not been opening since 9 am. I have salaries of twelve employees to pay today.", "Net banking outage", "negative", [M,H]),
("I am not getting any OTP on my phone, so I can't complete any payment. Normal SMS are coming.", "OTP not received", "neutral", [L,M]),
("Forgot my internet banking password. The reset page says details do not match though I entered everything as per passbook.", "Digital profile or password reset issue", "neutral", [L,M]),
("Went to withdraw 10,000 at the station ATM. The machine made a sound but no cash came. SMS says 10,000 debited.", "ATM cash not dispensed but debited", "neutral", [M,H]),
("ATM gave me only 6,000 when I had asked for 8,000 and the full 8,000 is cut from my account.", "ATM partial cash dispensed", "neutral", [M,H]),
("Your ATM in our market has had no cash for ten days. The nearest other one is 7 km away.", "ATM card captured or out of service", "neutral", [L,M]),
("You have taken 590 rupees as penalty for low balance from my student account which is supposed to be zero balance.", "Minimum balance penalty dispute", "neutral", [L,M]),
("There is an entry of 885 called 'VAS chg' in my statement. I never subscribed to anything and the branch has no idea what it is. Stop looting customers.", "Undisclosed service charge", "negative", [L,M]),
("I raised a complaint in October, reference CR55512345. It was closed twice with a standard reply and my issue is exactly where it was. If this continues I will write to the Ombudsman.", "Complaint not resolved or ignored", "negative", [M,H]),
("The lady at counter 3 shouted at my 74 year old father and told him to come some other day.", "Rude or unhelpful staff", "negative", [L,M,H]),
("Tried your helpline five times today. Each time I was on hold for half an hour and then the line dropped.", "Call centre unreachable", "negative", [L,M]),
("I went to open a fixed deposit of 2 lakh. Later at home I found that the papers are for a life insurance plan with yearly premium.", "Insurance mis-sold with bank product", "negative", [M,H]),
]
rows = [{"id": f"GOLD-{i + 1:02d}", "text": t, "issue": iss, "sentiment": s, "priorities": p} for i, (t, iss, s, p) in enumerate(G)]
Path(__file__).resolve().parents[1].joinpath("tests/gold_complaints.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
print(len(rows))

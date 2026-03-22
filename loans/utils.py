from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from math import pow

from django.db.models import Sum

from .models import Customer


@dataclass
class EligibilityResult:
    customer_id: int
    approval: bool
    interest_rate: float
    corrected_interest_rate: float
    tenure: int
    monthly_installment: float
    credit_score: float
    message: str


def calculate_monthly_installment(loan_amount: float, annual_interest_rate: float, tenure: int) -> float:
    if annual_interest_rate == 0:
        return round(loan_amount / tenure, 2)

    monthly_rate = (annual_interest_rate / 100) / 12
    numerator = loan_amount * monthly_rate * pow(1 + monthly_rate, tenure)
    denominator = pow(1 + monthly_rate, tenure) - 1
    if denominator == 0:
        return 0.0
    return round(numerator / denominator, 2)


def _current_loans_qs(customer: Customer):
    return customer.loans.filter(end_date__gte=date.today())


def calculate_credit_score(customer: Customer) -> float:
    current_loans = _current_loans_qs(customer)
    current_loan_sum = current_loans.aggregate(total=Sum("loan_amount"))["total"] or 0.0

    if current_loan_sum > customer.approved_limit:
        return 0.0

    all_loans = customer.loans.all()
    total_loans = all_loans.count()

    total_tenure = all_loans.aggregate(total=Sum("tenure"))["total"] or 0
    total_emis_paid = all_loans.aggregate(total=Sum("emis_paid_on_time"))["total"] or 0

    if total_tenure > 0:
        on_time_ratio = min(total_emis_paid / total_tenure, 1.0)
    else:
        on_time_ratio = 1.0
    on_time_component = on_time_ratio * 35

    if total_loans == 0:
        past_loan_component = 20
    else:
        past_loan_component = max(0, 20 - (total_loans - 1) * 1.5)

    current_year = date.today().year
    loans_this_year = all_loans.filter(start_date__year=current_year).count()
    activity_component = max(0, 20 - loans_this_year * 4)

    approved_volume = all_loans.aggregate(total=Sum("loan_amount"))["total"] or 0.0
    if customer.approved_limit > 0:
        volume_ratio = min(approved_volume / customer.approved_limit, 2)
    else:
        volume_ratio = 2
    volume_component = max(0, 25 - (volume_ratio * 12.5))

    score = on_time_component + past_loan_component + activity_component + volume_component
    return round(max(0, min(100, score)), 2)


def check_eligibility(
    customer: Customer, loan_amount: float, interest_rate: float, tenure: int
) -> EligibilityResult:
    credit_score = calculate_credit_score(customer)

    corrected_rate = interest_rate
    approval = False
    message = "Loan not approved"

    if credit_score > 50:
        approval = True
        message = "Loan approved"
    elif 30 < credit_score <= 50:
        corrected_rate = max(interest_rate, 12.0)
        approval = interest_rate > 12.0
        message = "Loan approved" if approval else "Loan not approved: interest rate must be greater than 12%"
    elif 10 < credit_score <= 30:
        corrected_rate = max(interest_rate, 16.0)
        approval = interest_rate > 16.0
        message = "Loan approved" if approval else "Loan not approved: interest rate must be greater than 16%"
    else:
        message = "Loan not approved: low credit score"

    monthly_installment = calculate_monthly_installment(loan_amount, corrected_rate, tenure)

    existing_emi_sum = _current_loans_qs(customer).aggregate(total=Sum("monthly_repayment"))["total"] or 0.0
    if existing_emi_sum + monthly_installment > (0.5 * customer.monthly_salary):
        approval = False
        message = "Loan not approved: total current EMIs exceed 50% of monthly salary"

    return EligibilityResult(
        customer_id=customer.customer_id,
        approval=approval,
        interest_rate=interest_rate,
        corrected_interest_rate=corrected_rate,
        tenure=tenure,
        monthly_installment=monthly_installment,
        credit_score=credit_score,
        message=message,
    )

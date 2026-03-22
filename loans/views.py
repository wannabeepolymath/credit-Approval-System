from __future__ import annotations

from calendar import monthrange
from datetime import date

from django.db import IntegrityError
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Customer, Loan
from .serializers import (
    CreateLoanRequestSerializer,
    CustomerLoanListSerializer,
    EligibilityRequestSerializer,
    LoanDetailSerializer,
    RegisterRequestSerializer,
)
from .utils import check_eligibility


def _add_months(source_date: date, months: int) -> date:
    month_index = source_date.month - 1 + months
    year = source_date.year + (month_index // 12)
    month = (month_index % 12) + 1
    day = min(source_date.day, monthrange(year, month)[1])
    return date(year, month, day)


class RegisterView(APIView):
    def post(self, request):
        serializer = RegisterRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        approved_limit = int(round(36 * data["monthly_income"], -5))

        try:
            customer = Customer.objects.create(
                first_name=data["first_name"],
                last_name=data["last_name"],
                age=data["age"],
                monthly_salary=data["monthly_income"],
                approved_limit=approved_limit,
                phone_number=data["phone_number"],
                current_debt=0.0,
            )
        except IntegrityError:
            return Response(
                {
                    "phone_number": [
                        "A customer with this phone number already exists."
                    ]
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "customer_id": customer.customer_id,
                "name": f"{customer.first_name} {customer.last_name}",
                "age": customer.age,
                "monthly_income": customer.monthly_salary,
                "approved_limit": customer.approved_limit,
                "phone_number": customer.phone_number,
            },
            status=status.HTTP_201_CREATED,
        )


class CheckEligibilityView(APIView):
    def post(self, request):
        serializer = EligibilityRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        customer = get_object_or_404(Customer, customer_id=data["customer_id"])
        result = check_eligibility(
            customer=customer,
            loan_amount=data["loan_amount"],
            interest_rate=data["interest_rate"],
            tenure=data["tenure"],
        )

        return Response(
            {
                "customer_id": result.customer_id,
                "approval": result.approval,
                "interest_rate": result.interest_rate,
                "corrected_interest_rate": result.corrected_interest_rate,
                "tenure": result.tenure,
                "monthly_installment": result.monthly_installment,
            },
            status=status.HTTP_200_OK,
        )


class CreateLoanView(APIView):
    def post(self, request):
        serializer = CreateLoanRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        customer = get_object_or_404(Customer, customer_id=data["customer_id"])
        result = check_eligibility(
            customer=customer,
            loan_amount=data["loan_amount"],
            interest_rate=data["interest_rate"],
            tenure=data["tenure"],
        )

        if not result.approval:
            return Response(
                {
                    "loan_id": None,
                    "customer_id": customer.customer_id,
                    "loan_approved": False,
                    "message": result.message,
                    "monthly_installment": result.monthly_installment,
                },
                status=status.HTTP_200_OK,
            )

        start_date = date.today()
        loan = Loan.objects.create(
            customer=customer,
            loan_amount=data["loan_amount"],
            tenure=data["tenure"],
            interest_rate=result.corrected_interest_rate,
            monthly_repayment=result.monthly_installment,
            emis_paid_on_time=0,
            start_date=start_date,
            end_date=_add_months(start_date, data["tenure"]),
        )

        return Response(
            {
                "loan_id": loan.loan_id,
                "customer_id": customer.customer_id,
                "loan_approved": True,
                "message": "Loan approved",
                "monthly_installment": loan.monthly_repayment,
            },
            status=status.HTTP_201_CREATED,
        )


class ViewLoanView(APIView):
    def get(self, request, loan_id: int):
        loan = get_object_or_404(
            Loan.objects.select_related("customer"),
            loan_id=loan_id,
        )
        serializer = LoanDetailSerializer(loan)
        return Response(serializer.data, status=status.HTTP_200_OK)


class ViewCustomerLoansView(APIView):
    def get(self, request, customer_id: int):
        customer = get_object_or_404(Customer, customer_id=customer_id)
        loans = customer.loans.filter(end_date__gte=date.today()).order_by("loan_id")
        serializer = CustomerLoanListSerializer(loans, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

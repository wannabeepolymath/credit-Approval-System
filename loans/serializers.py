from rest_framework import serializers

from .models import Customer, Loan


class RegisterRequestSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    age = serializers.IntegerField(min_value=0)
    monthly_income = serializers.IntegerField(min_value=0)
    phone_number = serializers.IntegerField()


class EligibilityRequestSerializer(serializers.Serializer):
    customer_id = serializers.IntegerField()
    loan_amount = serializers.FloatField(min_value=0.01)
    interest_rate = serializers.FloatField(min_value=0)
    tenure = serializers.IntegerField(min_value=1)


class CreateLoanRequestSerializer(EligibilityRequestSerializer):
    pass


class CustomerLoanViewSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source="customer_id")

    class Meta:
        model = Customer
        fields = ("id", "first_name", "last_name", "phone_number", "age")


class LoanDetailSerializer(serializers.ModelSerializer):
    customer = CustomerLoanViewSerializer()
    monthly_installment = serializers.FloatField(source="monthly_repayment")

    class Meta:
        model = Loan
        fields = (
            "loan_id",
            "customer",
            "loan_amount",
            "interest_rate",
            "monthly_installment",
            "tenure",
        )


class CustomerLoanListSerializer(serializers.ModelSerializer):
    monthly_installment = serializers.FloatField(source="monthly_repayment")
    repayments_left = serializers.SerializerMethodField()

    class Meta:
        model = Loan
        fields = (
            "loan_id",
            "loan_amount",
            "interest_rate",
            "monthly_installment",
            "repayments_left",
        )

    def get_repayments_left(self, obj: Loan) -> int:
        remaining = obj.tenure - obj.emis_paid_on_time
        return remaining if remaining > 0 else 0

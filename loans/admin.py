from django.contrib import admin

from .models import Customer, Loan


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("customer_id", "first_name", "last_name", "phone_number", "approved_limit")
    search_fields = ("first_name", "last_name", "phone_number")


@admin.register(Loan)
class LoanAdmin(admin.ModelAdmin):
    list_display = ("loan_id", "customer", "loan_amount", "interest_rate", "monthly_repayment")
    search_fields = ("loan_id", "customer__customer_id")

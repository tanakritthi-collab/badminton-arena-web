import os
from django.db import models
from django.utils import timezone


def get_thai_today_date():
    tz_th = timezone.get_fixed_timezone(420)  # UTC+7
    return timezone.now().astimezone(tz_th).date()


class Venue(models.Model):
    name = models.CharField(max_length=255)
    address = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'Venues'
        managed = 'DATABASE_URL' in os.environ

    def __str__(self):
        return self.name


class Court(models.Model):
    venue = models.ForeignKey(Venue, on_delete=models.CASCADE, db_column='venue_id', blank=True, null=True)
    court_number = models.CharField(max_length=50)
    description = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        db_table = 'Courts'
        managed = 'DATABASE_URL' in os.environ

    def __str__(self):
        return f"Court {self.court_number}"


class Equipment(models.Model):
    code_key = models.CharField(max_length=50)
    name = models.CharField(max_length=255)
    price_per_unit = models.DecimalField(max_digits=10, decimal_places=2)
    unit_label = models.CharField(max_length=50)
    stock_quantity = models.IntegerField(default=20)
    rented_quantity = models.IntegerField(default=0)
    initial_stock = models.IntegerField(default=20)
    last_restock_date = models.DateField(default=get_thai_today_date, blank=True, null=True)

    class Meta:
        db_table = 'Equipment'
        managed = 'DATABASE_URL' in os.environ

    def __str__(self):
        return f"{self.name} (เหลือ {self.stock_quantity})"


class CustomUser(models.Model):
    username = models.CharField(max_length=150)
    password = models.CharField(max_length=255)
    is_staff = models.BooleanField(default=False, blank=True, null=True)
    date_joined = models.DateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'Users'
        managed = 'DATABASE_URL' in os.environ

    def __str__(self):
        return self.username


class CourtBooking(models.Model):
    customer_name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=20)
    venue_name = models.CharField(max_length=255, default='Sripatum University (SPU Badminton Arena)')
    court_number = models.CharField(max_length=50)
    booking_date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    equipment_summary = models.TextField(blank=True, null=True)
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    created_at = models.DateTimeField(auto_now_add=True, blank=True, null=True)

    class Meta:
        db_table = 'CourtBookings'
        managed = 'DATABASE_URL' in os.environ

    def __str__(self):
        return f"{self.customer_name} - {self.court_number}"
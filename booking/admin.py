from django.contrib import admin
from .models import Venue, Court, Equipment, CustomUser, CourtBooking

admin.site.register(Venue)
admin.site.register(Court)
admin.site.register(Equipment)
admin.site.register(CustomUser)
admin.site.register(CourtBooking)
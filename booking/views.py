from django.shortcuts import render, redirect, get_object_or_404
from .models import CourtBooking, Venue, Court, Equipment, CustomUser
from django.db.models import Q
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.models import User
from django.contrib.auth import login, authenticate, logout
from datetime import datetime, timedelta, timezone
import json
import re

TIME_SLOTS = [
    {'value': '09:00-10:30', 'label': '09:00 - 10:30', 'start': '09:00', 'end': '10:30'},
    {'value': '10:30-12:00', 'label': '10:30 - 12:00', 'start': '10:30', 'end': '12:00'},
    {'value': '13:00-14:30', 'label': '13:00 - 14:30', 'start': '13:00', 'end': '14:30'},
    {'value': '14:30-16:00', 'label': '14:30 - 16:00', 'start': '14:30', 'end': '16:00'},
    {'value': '16:00-17:30', 'label': '16:00 - 17:30', 'start': '16:00', 'end': '17:30'},
    {'value': '18:00-19:30', 'label': '18:00 - 19:30', 'start': '18:00', 'end': '19:30'},
]


def get_thai_today():
    tz_th = timezone(timedelta(hours=7))
    return datetime.now(tz_th).date()


def restock_equipment_if_new_day():
    today = get_thai_today()
    items = Equipment.objects.all()
    for item in items:
        last_date = getattr(item, 'last_restock_date', None)
        init_stock = getattr(item, 'initial_stock', None)
        if init_stock is None:
            init_stock = item.stock_quantity + item.rented_quantity

        if last_date is None or last_date < today:
            item.stock_quantity = max(0, int(init_stock))
            item.rented_quantity = 0
            if hasattr(item, 'last_restock_date'):
                item.last_restock_date = today
                item.save(update_fields=['stock_quantity', 'rented_quantity', 'last_restock_date'])
            else:
                item.save(update_fields=['stock_quantity', 'rented_quantity'])


def get_7_days_options():
    today = get_thai_today()
    days_list = []
    for i in range(7):
        d = today + timedelta(days=i)
        day_name = "วันนี้ (Today)" if i == 0 else ("พรุ่งนี้ (Tomorrow)" if i == 1 else d.strftime('%A'))
        days_list.append({
            'value': d.strftime('%Y-%m-%d'),
            'label': f"{d.strftime('%d/%m/%Y')} - {day_name}"
        })
    return days_list


def get_today_schedule_data():
    today = get_thai_today()
    courts_list = Court.objects.select_related('venue').all().order_by('court_number')
    today_bookings = CourtBooking.objects.filter(booking_date=today)
    today_schedule = []
    available_slots_today_count = 0

    for court in courts_list:
        slots_status = []
        free_count = 0
        for slot in TIME_SLOTS:
            is_booked = any(
                str(b.court_number).strip() == str(court.court_number).strip() and
                b.start_time.strftime('%H:%M') < slot['end'] and
                b.end_time.strftime('%H:%M') > slot['start']
                for b in today_bookings
            )
            if not is_booked:
                free_count += 1
                available_slots_today_count += 1
            slots_status.append({
                'label': slot['label'],
                'value': slot['value'],
                'is_booked': is_booked
            })
        today_schedule.append({
            'court': court,
            'slots': slots_status,
            'free_count': free_count
        })
    max_daily_slots = courts_list.count() * len(TIME_SLOTS) if courts_list.exists() else 24
    return today, courts_list, today_bookings, today_schedule, available_slots_today_count, max_daily_slots


# 1. หน้าแรก
def index(request):
    restock_equipment_if_new_day()
    search_query = request.GET.get('search', '')
    today, courts_list, today_bookings, today_schedule, available_slots_today_count, max_daily_slots = get_today_schedule_data()
    equipments_list = Equipment.objects.all()

    if request.user.is_authenticated:
        if request.user.is_staff:
            base_qs = CourtBooking.objects.all()
        else:
            receipt_id = request.session.get(f'receipt_user_{request.user.id}')
            if receipt_id:
                base_qs = CourtBooking.objects.filter(Q(customer_name=request.user.username) | Q(pk=receipt_id))
            else:
                base_qs = CourtBooking.objects.filter(customer_name=request.user.username)
    else:
        base_qs = CourtBooking.objects.none()

    if search_query and request.user.is_authenticated:
        bookings_qs = base_qs.filter(
            Q(customer_name__icontains=search_query) |
            Q(court_number__icontains=search_query) |
            Q(venue_name__icontains=search_query)
        ).order_by('-booking_date', '-id')
    else:
        bookings_qs = base_qs.order_by('-booking_date', '-id')

    for b in bookings_qs:
        b.venue_name = getattr(b, 'venue_name', None) or 'Sripatum University'
        b.display_username = request.user.username if ('?' in (b.customer_name or '') and not request.user.is_staff) else b.customer_name
        b.equipment_text = getattr(b, 'equipment_summary', None) or 'No Equipment'
        b.total_price = getattr(b, 'total_price', None) or 150

    latest_receipt = None
    just_booked = request.session.pop('just_booked', False)
    if request.user.is_authenticated:
        receipt_id = request.session.get(f'receipt_user_{request.user.id}')
        if receipt_id:
            latest_receipt = CourtBooking.objects.filter(pk=receipt_id).first()
            if latest_receipt:
                latest_receipt.venue_name = getattr(latest_receipt, 'venue_name', None) or 'Sripatum University'
                latest_receipt.display_username = request.user.username if '?' in (latest_receipt.customer_name or '') else latest_receipt.customer_name
                latest_receipt.equipment_text = getattr(latest_receipt, 'equipment_summary', None) or 'No Equipment'
                latest_receipt.total_price = getattr(latest_receipt, 'total_price', None) or 150

    all_bookings_qs = CourtBooking.objects.all()
    total_bookings_count = all_bookings_qs.count()
    today_bookings_count = today_bookings.count()
    occupancy_rate = round((today_bookings_count / max_daily_slots) * 100, 1) if max_daily_slots > 0 else 0
    total_revenue = sum(getattr(b, 'total_price', 150) or 150 for b in all_bookings_qs)

    context = {
        'bookings': bookings_qs,
        'equipments_list': equipments_list,
        'today_date': today,
        'today_schedule': today_schedule,
        'available_slots_today_count': available_slots_today_count,
        'max_daily_slots': max_daily_slots,
        'search_query': search_query,
        'latest_receipt': latest_receipt,
        'just_booked': just_booked,
        'total_bookings_count': total_bookings_count,
        'today_bookings_count': today_bookings_count,
        'occupancy_rate': occupancy_rate,
        'total_revenue': total_revenue,
    }
    return render(request, 'booking/index.html', context)


def get_booked_slots_json():
    today = get_thai_today()
    end_date = today + timedelta(days=6)
    qs = CourtBooking.objects.filter(booking_date__range=[today, end_date])
    booked_list = []
    for b in qs:
        booked_list.append({
            'date': b.booking_date.strftime('%Y-%m-%d'),
            'court': str(b.court_number).strip(),
            'start': b.start_time.strftime('%H:%M'),
            'end': b.end_time.strftime('%H:%M'),
        })
    return json.dumps(booked_list)


# 2. หน้าจองสนาม
def create_booking(request):
    if not request.user.is_authenticated:
        messages.error(request, 'Please login first.')
        return redirect('/admin/login/')

    restock_equipment_if_new_day()

    today, courts_list, today_bookings, today_schedule, available_slots_today_count, max_daily_slots = get_today_schedule_data()
    date_options = get_7_days_options()
    booked_slots_json = get_booked_slots_json()
    venues_list = Venue.objects.all()
    equipments_list = Equipment.objects.all()

    racket_eq = Equipment.objects.filter(code_key__iexact='racket').first()
    shuttle_eq = Equipment.objects.filter(code_key__iexact='shuttle').first()

    pre_court = request.GET.get('court', '')
    pre_slot = request.GET.get('slot', '')

    if request.method == "POST":
        username_val = request.user.username.strip()
        phone = request.POST.get('phone', '').strip()
        venue = request.POST.get('venue', 'Sripatum University (SPU Badminton Arena)')
        court = request.POST.get('court')
        date = request.POST.get('date')
        start = request.POST.get('start')
        end = request.POST.get('end')

        racket_qty = int(request.POST.get('racket_qty') or 0)
        shuttle_qty = int(request.POST.get('shuttle_qty') or 0)

        common_ctx = {
            'data': request.POST,
            'today_date': today,
            'today_schedule': today_schedule,
            'available_slots_today_count': available_slots_today_count,
            'max_daily_slots': max_daily_slots,
            'date_options': date_options,
            'booked_slots_json': booked_slots_json,
            'venues_list': venues_list,
            'courts_list': courts_list,
            'equipments_list': equipments_list,
            'racket_eq': racket_eq,
            'shuttle_eq': shuttle_eq,
        }

        if not re.match(r'^\d{10}$', phone):
            common_ctx['error'] = 'กรุณากรอกเบอร์โทรศัพท์เป็นตัวเลขให้ครบ 10 หลัก (เช่น 0812345678)'
            return render(request, 'booking/form.html', common_ctx)

        if not re.match(r'^[A-Za-z0-9_]+$', username_val):
            common_ctx['error'] = 'บัญชีของคุณมีอักษรภาษาไทย กรุณาสมัครสมาชิกใหม่ด้วยชื่อภาษาอังกฤษล้วน (A-Z, 0-9)'
            return render(request, 'booking/form.html', common_ctx)

        is_booked = CourtBooking.objects.filter(
            court_number=court,
            booking_date=date,
            start_time__lt=end,
            end_time__gt=start
        ).exists()

        if is_booked:
            common_ctx['error'] = 'สนามและช่วงเวลานี้ถูกจองไปแล้ว กรุณาเลือกเวลาอื่น'
            return render(request, 'booking/form.html', common_ctx)

        if racket_eq and racket_qty > racket_eq.stock_quantity:
            common_ctx['error'] = f'ไม้แบดมินตันในคลังไม่เพียงพอ (คงเหลือ {racket_eq.stock_quantity} คู่)'
            return render(request, 'booking/form.html', common_ctx)

        if shuttle_eq and shuttle_qty > shuttle_eq.stock_quantity:
            common_ctx['error'] = f'ลูกแบดมินตันในคลังไม่เพียงพอ (คงเหลือ {shuttle_eq.stock_quantity} ชุด)'
            return render(request, 'booking/form.html', common_ctx)

        base_price = 150
        extra_price = 0
        item_labels = []

        if racket_qty > 0:
            unit_p = int(racket_eq.price_per_unit) if racket_eq else 60
            cost = racket_qty * unit_p
            extra_price += cost
            item_labels.append(f"Racket {racket_qty} Pair(s) (+{cost} THB)")
            if racket_eq:
                racket_eq.stock_quantity = max(0, racket_eq.stock_quantity - racket_qty)
                racket_eq.rented_quantity += racket_qty
                racket_eq.save(update_fields=['stock_quantity', 'rented_quantity'])

        if shuttle_qty > 0:
            unit_p = int(shuttle_eq.price_per_unit) if shuttle_eq else 40
            cost = shuttle_qty * unit_p
            extra_price += cost
            item_labels.append(f"Shuttlecock {shuttle_qty * 4} pcs (+{cost} THB)")
            if shuttle_eq:
                shuttle_eq.stock_quantity = max(0, shuttle_eq.stock_quantity - shuttle_qty)
                shuttle_eq.rented_quantity += shuttle_qty
                shuttle_eq.save(update_fields=['stock_quantity', 'rented_quantity'])

        total_price = base_price + extra_price
        items_text = ", ".join(item_labels) if item_labels else "No Equipment"

        new_booking = CourtBooking.objects.create(
            customer_name=username_val,
            phone_number=phone,
            venue_name=venue,
            court_number=court,
            booking_date=date,
            start_time=start,
            end_time=end,
            equipment_summary=items_text,
            total_price=total_price
        )

        request.session[f'receipt_user_{request.user.id}'] = new_booking.id
        request.session['just_booked'] = True
        return redirect('index')

    return render(request, 'booking/form.html', {
        'data': {'court': pre_court, 'slot': pre_slot},
        'today_date': today,
        'today_schedule': today_schedule,
        'available_slots_today_count': available_slots_today_count,
        'max_daily_slots': max_daily_slots,
        'date_options': date_options,
        'booked_slots_json': booked_slots_json,
        'venues_list': venues_list,
        'courts_list': courts_list,
        'equipments_list': equipments_list,
        'racket_eq': racket_eq,
        'shuttle_eq': shuttle_eq,
    })


@staff_member_required
def update_booking(request, booking_id):
    restock_equipment_if_new_day()
    booking = get_object_or_404(CourtBooking, pk=booking_id)
    today, courts_list, today_bookings, today_schedule, available_slots_today_count, max_daily_slots = get_today_schedule_data()
    date_options = get_7_days_options()
    booked_slots_json = get_booked_slots_json()
    venues_list = Venue.objects.all()
    equipments_list = Equipment.objects.all()
    racket_eq = Equipment.objects.filter(code_key__iexact='racket').first()
    shuttle_eq = Equipment.objects.filter(code_key__iexact='shuttle').first()

    summary = booking.equipment_summary or ''
    r_match = re.search(r'Racket (\d+) Pair', summary)
    old_racket_qty = int(r_match.group(1)) if r_match else 0
    s_match = re.search(r'Shuttlecock (\d+) pcs', summary)
    old_shuttle_qty = (int(s_match.group(1)) // 4) if s_match else 0
    existing_slot = f"{booking.start_time.strftime('%H:%M')}-{booking.end_time.strftime('%H:%M')}"

    if request.method == "POST":
        original_customer = booking.customer_name
        phone = (request.POST.get('phone') or booking.phone_number).strip()
        court = request.POST.get('court')
        venue = request.POST.get('venue') or booking.venue_name
        date = request.POST.get('date')
        start = request.POST.get('start') or booking.start_time.strftime('%H:%M')
        end = request.POST.get('end') or booking.end_time.strftime('%H:%M')

        racket_qty = int(request.POST.get('racket_qty') or 0)
        shuttle_qty = int(request.POST.get('shuttle_qty') or 0)

        common_ctx = {
            'booking': booking,
            'existing_slot': existing_slot,
            'old_racket_qty': old_racket_qty,
            'old_shuttle_qty': old_shuttle_qty,
            'today_date': today,
            'today_schedule': today_schedule,
            'available_slots_today_count': available_slots_today_count,
            'max_daily_slots': max_daily_slots,
            'date_options': date_options,
            'booked_slots_json': booked_slots_json,
            'venues_list': venues_list,
            'courts_list': courts_list,
            'equipments_list': equipments_list,
            'racket_eq': racket_eq,
            'shuttle_eq': shuttle_eq,
        }

        if not re.match(r'^\d{10}$', phone):
            common_ctx['error'] = 'กรุณากรอกเบอร์โทรศัพท์เป็นตัวเลขให้ครบ 10 หลัก (เช่น 0812345678)'
            return render(request, 'booking/form.html', common_ctx)

        is_booked = CourtBooking.objects.filter(
            court_number=court,
            booking_date=date,
            start_time__lt=end,
            end_time__gt=start
        ).exclude(pk=booking_id).exists()

        if is_booked:
            common_ctx['error'] = 'Cannot update: Time slot is already booked.'
            return render(request, 'booking/form.html', common_ctx)

        if racket_eq and racket_qty != old_racket_qty:
            diff_r = racket_qty - old_racket_qty
            racket_eq.stock_quantity = max(0, racket_eq.stock_quantity - diff_r)
            racket_eq.rented_quantity = max(0, racket_eq.rented_quantity + diff_r)
            racket_eq.save(update_fields=['stock_quantity', 'rented_quantity'])

        if shuttle_eq and shuttle_qty != old_shuttle_qty:
            diff_s = shuttle_qty - old_shuttle_qty
            shuttle_eq.stock_quantity = max(0, shuttle_eq.stock_quantity - diff_s)
            shuttle_eq.rented_quantity = max(0, shuttle_eq.rented_quantity + diff_s)
            shuttle_eq.save(update_fields=['stock_quantity', 'rented_quantity'])

        base_price = 150
        extra_price = 0
        item_labels = []

        if racket_qty > 0:
            cost = racket_qty * 60
            extra_price += cost
            item_labels.append(f"Racket {racket_qty} Pair(s) (+{cost} THB)")

        if shuttle_qty > 0:
            cost = shuttle_qty * 40
            extra_price += cost
            item_labels.append(f"Shuttlecock {shuttle_qty * 4} pcs (+{cost} THB)")

        booking.customer_name = original_customer
        booking.phone_number = phone
        booking.venue_name = venue
        booking.court_number = court
        booking.booking_date = date
        booking.start_time = start
        booking.end_time = end
        booking.equipment_summary = ", ".join(item_labels) if item_labels else "No Equipment"
        booking.total_price = base_price + extra_price
        booking.save()

        messages.info(request, f"อัปเดตข้อมูลการจองของ {original_customer} เรียบร้อยแล้ว!")
        return redirect('index')

    return render(request, 'booking/form.html', {
        'booking': booking,
        'existing_slot': existing_slot,
        'old_racket_qty': old_racket_qty,
        'old_shuttle_qty': old_shuttle_qty,
        'today_date': today,
        'today_schedule': today_schedule,
        'available_slots_today_count': available_slots_today_count,
        'max_daily_slots': max_daily_slots,
        'date_options': date_options,
        'booked_slots_json': booked_slots_json,
        'venues_list': venues_list,
        'courts_list': courts_list,
        'equipments_list': equipments_list,
        'racket_eq': racket_eq,
        'shuttle_eq': shuttle_eq,
    })


def delete_booking(request, booking_id):
    if not request.user.is_authenticated:
        messages.error(request, 'Please login first.')
        return redirect('index')

    booking = get_object_or_404(CourtBooking, pk=booking_id)

    receipt_id = request.session.get(f'receipt_user_{request.user.id}')
    if not request.user.is_staff and booking.customer_name != request.user.username and booking.id != receipt_id:
        messages.error(request, 'You do not have permission to delete this booking.')
        return redirect('index')

    summary = booking.equipment_summary or ''
    r_match = re.search(r'Racket (\d+) Pair', summary)
    if r_match:
        qty = int(r_match.group(1))
        racket_eq = Equipment.objects.filter(code_key__iexact='racket').first()
        if racket_eq:
            racket_eq.stock_quantity += qty
            racket_eq.rented_quantity = max(0, racket_eq.rented_quantity - qty)
            racket_eq.save(update_fields=['stock_quantity', 'rented_quantity'])

    s_match = re.search(r'Shuttlecock (\d+) pcs', summary)
    if s_match:
        qty = int(s_match.group(1)) // 4
        shuttle_eq = Equipment.objects.filter(code_key__iexact='shuttle').first()
        if shuttle_eq:
            shuttle_eq.stock_quantity += qty
            shuttle_eq.rented_quantity = max(0, shuttle_eq.rented_quantity - qty)
            shuttle_eq.save(update_fields=['stock_quantity', 'rented_quantity'])

    booking.delete()
    messages.warning(request, "Booking cancelled and equipment returned to stock.")
    return redirect('index')


# 3. หน้าติดต่อเรา
def contact(request):
    venue_info = Venue.objects.first()
    context = {
        'venue_info': venue_info,
    }
    if request.user.is_authenticated and request.user.is_staff:
        context.update({
            'venues_list': Venue.objects.all(),
            'courts_list': Court.objects.select_related('venue').all().order_by('court_number'),
            'equipments_list': Equipment.objects.all(),
            'all_bookings_db': CourtBooking.objects.all().order_by('-id'),
            'db_users_list': CustomUser.objects.all().order_by('-date_joined'),
        })
    return render(request, 'booking/contact.html', context)


# สมัครสมาชิก (บังคับชื่อภาษาอังกฤษ A-Z, a-z, 0-9 เท่านั้น)
def register_customer(request):
    if request.method == "POST":
        username = request.POST.get('reg_username', '').strip()
        password = request.POST.get('reg_password', '')
        confirm_password = request.POST.get('reg_confirm_password', '')

        if not username or not password:
            messages.error(request, 'กรุณากรอกข้อมูลให้ครบทุกช่อง')
            return redirect('/admin/login/')

        if not re.match(r'^[A-Za-z0-9_]+$', username):
            messages.error(request, 'Username ต้องเป็นภาษาอังกฤษและตัวเลขเท่านั้น (A-Z, a-z, 0-9) ห้ามใช้ภาษาไทยหรือเว้นวรรค')
            return redirect('/admin/login/')

        if password != confirm_password:
            messages.error(request, 'รหัสผ่านทั้ง 2 ช่องไม่ตรงกัน')
            return redirect('/admin/login/')

        if User.objects.filter(username=username).exists():
            messages.error(request, 'Username นี้ถูกใช้งานแล้ว กรุณาใช้ชื่ออื่น')
            return redirect('/admin/login/')

        user = User.objects.create_user(username=username, password=password)
        CustomUser.objects.create(
            username=user.username,
            password=user.password,
            is_staff=user.is_staff,
            date_joined=user.date_joined
        )
        login(request, user)
        messages.success(request, f'สมัครสมาชิกสำเร็จ! ยินดีต้อนรับคุณ {username}')
        return redirect('index')

    return redirect('/admin/login/')


def login_customer(request):
    if request.method == "POST":
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            messages.success(request, f'Welcome back, {user.username}!')
            return redirect('index')
        else:
            messages.error(request, 'Invalid username or password.')
            return redirect('/admin/login/')

    return redirect('/admin/login/')


def logout_view(request):
    logout(request)
    messages.info(request, "Logged out successfully.")
    return redirect('index')
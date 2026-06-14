from aiogram.fsm.state import State, StatesGroup


class BookingStates(StatesGroup):
    consent = State()
    name = State()
    birth_date = State()
    phone = State()
    doctor = State()
    service = State()
    date = State()
    time = State()
    purpose = State()
    confirm = State()
    cancel_reason = State()
    reschedule_date = State()
    reschedule_time = State()

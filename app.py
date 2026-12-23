import os
import random
import re

import streamlit as st

import bot
import db

st.set_page_config(page_title="Movie Booking Assistant", page_icon="🎬")

# Streamlit secrets -> environment variables
for key in ("GROQ_API_KEY", "DATABASE_URL"):
    try:
        os.environ[key] = st.secrets[key]
    except Exception:
        pass

db.init()
state = st.session_state
state.setdefault("chat", [("assistant", "Vanakkam! Ask about movies, book a ticket, "
                                        "check your ticket or cancel it.")])


def say(text):
    state.chat.append(("assistant", text))


def finish(text):
    say(text)
    for key in ("mode", "ticket", "code", "tries", "ask_id"):
        state.pop(key, None)
    st.rerun()


def movie_list():
    lines = []
    for name, price in db.movies().items():
        times = sorted({s[-8:] for s in db.show_times(name)})
        lines.append(f"- **{name}** — Rs.{price:.0f} ({', '.join(times)})")
    return "Now showing:\n" + "\n".join(lines)


def booking_form():
    st.subheader("Book tickets")
    movie = st.selectbox("Movie", list(db.movies()))
    location = st.selectbox("Location", db.LOCATIONS)
    show = st.selectbox("Show", db.show_times(movie))
    seats = st.multiselect("Seats (max 6)", db.free_seats(movie, show, location), max_selections=6)
    name = st.text_input("Your name").strip()
    if seats:
        st.info(f"Total: Rs.{db.movies()[movie] * len(seats):.0f}")
    if st.button("Confirm booking", type="primary", disabled=not (seats and name)):
        ids = db.book(movie, location, show, seats, name)
        if ids is None:
            st.error("A selected seat was just booked. Please choose again.")
        else:
            finish(f"Booked! Ticket ID: **{', '.join(ids)}**\n\n{movie}, {location}, {show}, "
                   f"seat {', '.join(seats)}. Keep the ID and name to view or cancel.")


def find_form(action):
    st.subheader("Cancel a ticket" if action == "cancel" else "Ticket details")
    with st.form("find"):
        ticket_id = st.text_input("Ticket ID", value=state.get("ask_id", ""))
        name = st.text_input("Name used for booking")
        if st.form_submit_button("Find ticket"):
            ticket = db.find(ticket_id, name)
            if not ticket:
                st.error("No ticket matches that ID and name.")
            elif action == "details":
                finish(describe(ticket))
            else:
                state.ticket = ticket
                state.code = str(random.randint(100000, 999999))
                state.tries = 3


def describe(t):
    return (f"**Ticket {t['ticket_id']}**\n\n- Movie: {t['movie_name']}\n"
            f"- Show: {t['show_time']}\n- Seat: {t['seat_number']}\n"
            f"- Location: {t['location'] or 'Not recorded'}\n- Price: Rs.{t['ticket_price']:.0f}")


def cancel_confirm():
    t = state.ticket
    st.markdown(describe(t))
    st.warning(f"Your verification code is **{state.code}**")
    entered = st.text_input("Enter the code to confirm cancellation")
    if st.button("Cancel my ticket", type="primary"):
        if entered.strip() == state.code:
            ok = db.cancel(t["ticket_id"], t["customer_name"])
            finish(f"Ticket {t['ticket_id']} has been cancelled." if ok
                   else "That ticket could not be cancelled.")
        state.tries -= 1
        if state.tries <= 0:
            finish("Verification failed. Your ticket is still booked.")
        st.error(f"Wrong code. Attempts left: {state.tries}")


st.title("🎬 Movie Booking Assistant")
for role, text in state.chat:
    st.chat_message(role).markdown(text)

query = st.chat_input("e.g. I want to book a ticket")
if query:
    state.chat.append(("user", query))
    found = bot.intent(query)
    for key in ("mode", "ticket", "ask_id"):
        state.pop(key, None)
    if found in ("book", "cancel", "details"):
        state.mode = found
        match = re.search(r"\bt\d{3,}\b", query, re.I)
        state.ask_id = match.group().upper() if match else ""
        say("Please fill in the details below.")
    else:
        say({
            "human": "Sorry for the trouble. Please contact the theatre support desk.",
            "bye": "Thank you! Enjoy your movie.",
            "other": "I can help only with movies, booking, ticket details and cancellation.",
        }.get(found) or movie_list())
    st.rerun()

mode = state.get("mode")
if mode:
    if mode == "book":
        booking_form()
    elif state.get("ticket"):
        cancel_confirm()
    else:
        find_form(mode)
        if state.get("ticket"):
            st.rerun()
    if st.button("Close"):
        finish("Okay, closed. Nothing was changed.")

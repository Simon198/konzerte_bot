"""Integration tests for ``telegram.callback_query_handler``."""

from datetime import date
from unittest.mock import MagicMock

import pytest

from models.band import Band
from models.event import Event, Source
from models.genre import Genre
from models.user import Interest, GenreUnsubscription, Observed, User
from telegram import callback_query_handler, prodcast_message, send_events
from telegram.callback_data import CallbackData

pytestmark = pytest.mark.integration


def _event():
    return Event(
        dto_id="1", source=Source.BATSCHKAPP, band=Band(name="Band A"), city="F",
        location="L", event_date=date(2026, 6, 1),
    )


class TestInterested:
    def test_adds_interest_and_advances_on_active_event(
        self, wire, make_callback_query, fake_bot, monkeypatch
    ):
        wire(callback_query_handler, prodcast_message, send_events)
        advance = MagicMock()
        monkeypatch.setattr(callback_query_handler, "send_events_to_user", advance)
        event = _event()
        user = User(id=1, chat_id=100, username="alice", consent_given=True)
        user.observed.append(Observed(event=event, message_id=555))
        callback_query_handler.session.add_all([event, user])
        callback_query_handler.session.commit()

        callback_query_handler.handle_callback_query(
            make_callback_query(f"{CallbackData.INTERESTED.value};{event.id}")
        )

        assert len(user.interest) == 1
        assert user.interest[0].event_id == event.id
        fake_bot.edit_message_reply_markup.assert_called_once()
        markup = fake_bot.edit_message_reply_markup.call_args.kwargs["reply_markup"]
        assert markup.keyboard[0][0].text == "❌ Interesse zurücknehmen"
        advance.assert_called_once()

    def test_admin_interest_shows_broadcast_button(
        self, wire, make_callback_query, fake_bot, monkeypatch
    ):
        wire(callback_query_handler, prodcast_message, send_events)
        advance = MagicMock()
        monkeypatch.setattr(callback_query_handler, "send_events_to_user", advance)
        event = _event()
        admin = User(
            id=1, chat_id=100, username="alice", consent_given=True, is_admin=True
        )
        admin.observed.append(Observed(event=event, message_id=555))
        callback_query_handler.session.add_all([event, admin])
        callback_query_handler.session.commit()

        callback_query_handler.handle_callback_query(
            make_callback_query(f"{CallbackData.INTERESTED.value};{event.id}")
        )

        fake_bot.edit_message_reply_markup.assert_called_once()
        markup = fake_bot.edit_message_reply_markup.call_args.kwargs["reply_markup"]
        row = markup.keyboard[0]
        assert [button.text for button in row] == [
            "📣 Broadcast",
            "❌ Interesse zurücknehmen",
        ]

    def test_interest_on_old_event_does_not_advance(
        self, wire, make_callback_query, fake_bot, monkeypatch
    ):
        wire(callback_query_handler, prodcast_message, send_events)
        advance = MagicMock()
        monkeypatch.setattr(callback_query_handler, "send_events_to_user", advance)
        event = _event()
        newer_event = Event(
            dto_id="2", source=Source.BATSCHKAPP, band=Band(name="Band B"),
            city="F", location="L", event_date=date(2026, 6, 2),
        )
        user = User(id=1, chat_id=100, username="alice", consent_given=True)
        user.observed.append(Observed(event=event, message_id=100))
        user.observed.append(Observed(event=newer_event, message_id=200))
        callback_query_handler.session.add_all([event, newer_event, user])
        callback_query_handler.session.commit()

        callback_query_handler.handle_callback_query(
            make_callback_query(
                f"{CallbackData.INTERESTED.value};{event.id}", message_id=100
            )
        )

        assert len(user.interest) == 1
        fake_bot.edit_message_reply_markup.assert_called_once()
        advance.assert_not_called()


class TestNotInterested:
    def test_retract_interest_on_old_event_does_not_advance(
        self, wire, make_callback_query, fake_bot, monkeypatch
    ):
        wire(callback_query_handler, prodcast_message, send_events)
        advance = MagicMock()
        monkeypatch.setattr(callback_query_handler, "send_events_to_user", advance)
        event = _event()
        newer_event = Event(
            dto_id="2", source=Source.BATSCHKAPP, band=Band(name="Band B"),
            city="F", location="L", event_date=date(2026, 6, 2),
        )
        user = User(id=1, chat_id=100, username="alice", consent_given=True)
        user.interest.append(Interest(event=event))
        user.observed.append(Observed(event=event, message_id=100))
        user.observed.append(Observed(event=newer_event, message_id=200))
        callback_query_handler.session.add_all([event, newer_event, user])
        callback_query_handler.session.commit()

        callback_query_handler.handle_callback_query(
            make_callback_query(
                f"{CallbackData.NOT_INTERESTED.value};{event.id}", message_id=100
            )
        )

        assert user.interest == []
        fake_bot.edit_message_reply_markup.assert_called_once()
        markup = fake_bot.edit_message_reply_markup.call_args.kwargs["reply_markup"]
        assert markup.keyboard[0][0].text == "✅ Interesse"
        advance.assert_not_called()

    def test_skip_active_event_shows_interest_and_advances(
        self, wire, make_callback_query, fake_bot, monkeypatch
    ):
        wire(callback_query_handler, prodcast_message, send_events)
        advance = MagicMock()
        monkeypatch.setattr(callback_query_handler, "send_events_to_user", advance)
        event = _event()
        user = User(id=1, chat_id=100, username="alice", consent_given=True)
        user.observed.append(Observed(event=event, message_id=555))
        callback_query_handler.session.add_all([event, user])
        callback_query_handler.session.commit()

        callback_query_handler.handle_callback_query(
            make_callback_query(f"{CallbackData.NOT_INTERESTED.value};{event.id}")
        )

        assert user.interest == []
        fake_bot.edit_message_reply_markup.assert_called_once()
        markup = fake_bot.edit_message_reply_markup.call_args.kwargs["reply_markup"]
        assert markup.keyboard[0][0].text == "✅ Interesse"
        advance.assert_called_once()


class TestBroadcast:
    def test_admin_broadcasts_event(
        self, wire, make_callback_query, fake_bot, monkeypatch
    ):
        wire(callback_query_handler, prodcast_message, send_events)
        broadcast = MagicMock()
        monkeypatch.setattr(
            callback_query_handler, "broadcast_event_to_users", broadcast
        )
        event = _event()
        admin = User(id=1, chat_id=100, username="alice", is_admin=True)
        admin.interest.append(Interest(event=event))
        callback_query_handler.session.add_all([event, admin])
        callback_query_handler.session.commit()

        callback_query_handler.handle_callback_query(
            make_callback_query(f"{CallbackData.BROADCAST.value};{event.id}")
        )

        broadcast.assert_called_once_with(
            event, exclude_user_id=admin.id, broadcaster_name="@alice"
        )
        fake_bot.send_message.assert_called_once()
        assert "gesendet" in fake_bot.send_message.call_args.kwargs["text"]

    def test_non_admin_cannot_broadcast(
        self, wire, make_callback_query, fake_bot, monkeypatch
    ):
        wire(callback_query_handler, prodcast_message, send_events)
        broadcast = MagicMock()
        monkeypatch.setattr(
            callback_query_handler, "broadcast_event_to_users", broadcast
        )
        event = _event()
        user = User(id=1, chat_id=100, username="alice")
        callback_query_handler.session.add_all([event, user])
        callback_query_handler.session.commit()

        callback_query_handler.handle_callback_query(
            make_callback_query(f"{CallbackData.BROADCAST.value};{event.id}")
        )

        broadcast.assert_not_called()
        fake_bot.send_message.assert_called_once()
        assert "keine Berechtigung" in fake_bot.send_message.call_args.kwargs["text"]


class TestConsent:
    def test_accept_marks_consent(self, wire, make_callback_query, fake_bot):
        wire(callback_query_handler, prodcast_message, send_events)
        callback_query_handler.session.add(User(id=1, chat_id=100, username="alice"))
        callback_query_handler.session.commit()

        callback_query_handler.handle_callback_query(
            make_callback_query(f"{CallbackData.CONSENT.value};accept")
        )

        user = callback_query_handler.session.get(User, 1)
        assert user.consent_given is True
        assert user.consent_version is not None

    def test_decline_does_not_grant_consent(self, wire, make_callback_query, fake_bot):
        wire(callback_query_handler, prodcast_message, send_events)
        callback_query_handler.session.add(User(id=1, chat_id=100, username="alice"))
        callback_query_handler.session.commit()

        callback_query_handler.handle_callback_query(
            make_callback_query(f"{CallbackData.CONSENT.value};decline")
        )

        assert callback_query_handler.session.get(User, 1).consent_given is False

    def test_accept_without_username_uses_first_name(
        self, wire, make_callback_query, fake_bot
    ):
        wire(callback_query_handler, prodcast_message, send_events)
        callback_query_handler.session.add_all([
            User(id=1, chat_id=100, username=None),
            User(id=99, chat_id=999, is_admin=True),
        ])
        callback_query_handler.session.commit()

        callback_query_handler.handle_callback_query(
            make_callback_query(
                f"{CallbackData.CONSENT.value};accept",
                user_id=1,
                username=None,
                first_name="Alice",
                last_name="Schmidt",
            )
        )

        texts = [
            call.kwargs.get("text", "") for call in fake_bot.send_message.call_args_list
        ]
        assert "Alice Schmidt tritt der Gang bei" in texts
        assert not any("@None" in text for text in texts)


class TestGenre:
    def test_toggles_genre_unsubscription(self, wire, make_callback_query, fake_bot):
        wire(callback_query_handler, prodcast_message, send_events)
        callback_query_handler.session.add(User(id=1, chat_id=100, username="alice"))
        callback_query_handler.session.add(Genre(id=5, name="Metal"))
        callback_query_handler.session.commit()

        callback_query_handler.handle_callback_query(
            make_callback_query(f"{CallbackData.GENRE.value};5")
        )

        user = callback_query_handler.session.get(User, 1)
        assert {u.genre_id for u in user.genre_unsubscriptions} == {5}

    def test_toggling_again_removes_unsubscription(
        self, wire, make_callback_query, fake_bot
    ):
        wire(callback_query_handler, prodcast_message, send_events)
        user = User(id=1, chat_id=100, username="alice")
        user.genre_unsubscriptions.append(GenreUnsubscription(genre_id=5))
        callback_query_handler.session.add(user)
        callback_query_handler.session.add(Genre(id=5, name="Metal"))
        callback_query_handler.session.commit()

        callback_query_handler.handle_callback_query(
            make_callback_query(f"{CallbackData.GENRE.value};5")
        )

        assert callback_query_handler.session.get(User, 1).genre_unsubscriptions == []

    def test_done_removes_keyboard(self, wire, make_callback_query, fake_bot):
        wire(callback_query_handler, prodcast_message, send_events)
        callback_query_handler.session.add(User(id=1, chat_id=100, username="alice"))
        callback_query_handler.session.commit()

        callback_query_handler.handle_callback_query(
            make_callback_query(f"{CallbackData.GENRE_DONE.value};done")
        )

        fake_bot.edit_message_reply_markup.assert_called_once()
        assert fake_bot.edit_message_reply_markup.call_args.kwargs["reply_markup"] is None

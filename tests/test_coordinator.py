from opensong.activity import Activity
from opensong.agent.coordinator import Connect, Coordinator, Disconnect, Kind, Message, Notify, Send
from opensong.agent.net import Opener, seal

BUDS = "AA:BB:CC:DD:EE:FF"
KEY = b"k" * 32


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def make(host, clock, connected=False):
    c = Coordinator(host, [BUDS], claim_timeout=2.0, clock=clock)
    c.on_connection(BUDS, connected)
    return c


def sends(actions):
    return [a.message for a in actions if isinstance(a, Send)]


def deliver(actions, *peers):
    out = []
    for msg in sends(actions):
        for p in peers:
            out += p.on_message(msg)
    return out


def test_media_takes_buds_from_idle_host():
    clock = Clock()
    pc, phone = make("pc", clock), make("phone", clock, connected=True)

    claim = pc.on_activity(Activity.MEDIA)
    assert [m.kind for m in sends(claim)] == [Kind.CLAIM]

    reply = deliver(claim, phone)
    assert Disconnect(BUDS) in reply
    assert [m.kind for m in sends(reply)] == [Kind.YIELD]

    assert deliver(reply, pc) == [Connect(BUDS)]


def test_media_does_not_steal_from_playing_host():
    clock = Clock()
    pc, phone = make("pc", clock), make("phone", clock, connected=True)
    phone.on_activity(Activity.MEDIA)

    reply = deliver(pc.on_activity(Activity.MEDIA), phone)
    assert [m.kind for m in sends(reply)] == [Kind.DENY]
    assert not any(isinstance(a, Disconnect) for a in reply)

    result = deliver(reply, pc)
    assert len(result) == 1 and isinstance(result[0], Notify)
    clock.t = 10
    assert pc.tick() == []  # denied claims must not fall through to a connect


def test_call_preempts_media():
    clock = Clock()
    pc, phone = make("pc", clock, connected=True), make("phone", clock)
    pc.on_activity(Activity.MEDIA)

    reply = deliver(phone.on_activity(Activity.CALL), pc)
    assert Disconnect(BUDS) in reply
    assert deliver(reply, phone) == [Connect(BUDS)]


def test_unanswered_claim_connects_after_timeout():
    clock = Clock()
    pc = make("pc", clock)
    pc.on_activity(Activity.MEDIA)
    clock.t = 1.0
    assert pc.tick() == []
    clock.t = 2.5
    assert pc.tick() == [Connect(BUDS)]


def test_claim_dropped_if_activity_stops_before_timeout():
    clock = Clock()
    pc = make("pc", clock)
    pc.on_activity(Activity.MEDIA)
    pc.on_activity(Activity.IDLE)
    clock.t = 5
    assert pc.tick() == []


def test_no_claim_when_already_connected():
    pc = make("pc", Clock(), connected=True)
    assert pc.on_activity(Activity.CALL) == []


def test_ignores_own_and_misaddressed_messages():
    pc = make("pc", Clock())
    pc.on_activity(Activity.MEDIA)
    assert pc.on_message(Message(Kind.YIELD, "pc", BUDS, to="pc")) == []
    assert pc.on_message(Message(Kind.YIELD, "phone", BUDS, to="tablet")) == []
    assert pc.on_message(Message(Kind.YIELD, "phone", "11:22:33:44:55:66", to="pc")) == []


def test_net_seal_open_roundtrip_and_replay():
    msg = Message(Kind.CLAIM, "pc", BUDS, priority=1, seq=7)
    data = seal(msg, KEY, now=1000.0)
    opener = Opener(KEY)
    assert opener.open(data, now=1001.0) == msg
    assert opener.open(data, now=1001.0) is None  # replay


def test_net_rejects_bad_key_and_stale():
    data = seal(Message(Kind.CLAIM, "pc", BUDS, seq=1), KEY, now=1000.0)
    assert Opener(b"x" * 32).open(data, now=1000.0) is None
    assert Opener(KEY).open(data, now=1100.0) is None
    tampered = data.replace(b'"priority":0', b'"priority":2')
    assert Opener(KEY).open(tampered, now=1000.0) is None

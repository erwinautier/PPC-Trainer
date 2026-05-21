import json
import uuid
from datetime import datetime
from pathlib import Path

import streamlit as st

st.set_page_config(
    page_title="Poker Hand Tracker",
    page_icon="🃏",
    layout="centered",
    initial_sidebar_state="collapsed",
)

st.markdown("""
<style>
    .main .block-container { padding: 0.5rem 0.8rem 3rem; max-width: 480px; }
    h1 { font-size: 1.5rem !important; margin-bottom: 0.3rem !important; }
    h2 { font-size: 1.15rem !important; }
    h3 { font-size: 1rem !important; }
    .stButton > button {
        width: 100%; border-radius: 10px;
        font-size: 1rem; padding: 0.45rem 0.2rem;
    }
    div[data-testid="stHorizontalBlock"] { gap: 0.25rem !important; }
    .stProgress > div > div { border-radius: 8px; }
    .card-display { font-size: 1.6rem; letter-spacing: 0.05rem; }
    .red-card { color: #c0392b; }
    .black-card { color: #1a1a2e; }
    div[data-testid="metric-container"] { background: #f8f9fa; border-radius: 8px; padding: 0.4rem; }
</style>
""", unsafe_allow_html=True)

# ── Constants ──────────────────────────────────────────────────────────────────

DATA_FILE = Path("poker_hands.json")

RANKS = ["A", "K", "Q", "J", "T", "9", "8", "7", "6", "5", "4", "3", "2"]
SUITS = ["♠", "♥", "♦", "♣"]
SUIT_TO_CODE = {"♠": "s", "♥": "h", "♦": "d", "♣": "c"}
CODE_TO_SUIT = {v: k for k, v in SUIT_TO_CODE.items()}
RED_SUITS = {"♥", "♦"}

POSITIONS_6MAX = ["SB", "BB", "LJ", "HJ", "CO", "BTN"]
POSITIONS_9MAX = ["SB", "BB", "UTG", "UTG+1", "UTG+2", "LJ", "HJ", "CO", "BTN"]

PF_ACTIONS = ["Fold", "Limp", "Open", "Call", "3-bet", "4-bet", "Shove", "Call Shove"]
PF_NEEDS_AMOUNT = {"Limp", "Open", "Call", "3-bet", "4-bet", "Shove", "Call Shove"}
POST_ACTIONS = ["Check", "Bet", "Call", "Raise", "Fold", "Shove", "Call Shove"]
POST_NEEDS_AMOUNT = {"Bet", "Call", "Raise", "Shove", "Call Shove"}

WIZARD_STEPS = ["Setup", "Cartes", "Préflop", "Flop", "Turn", "River", "Résultat"]

# ── Data layer ─────────────────────────────────────────────────────────────────

def load_data() -> dict:
    if DATA_FILE.exists():
        with open(DATA_FILE) as f:
            return json.load(f)
    return {"sessions": []}


def save_data(data: dict):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def active_session(data: dict) -> dict | None:
    for s in reversed(data["sessions"]):
        if not s.get("end_time"):
            return s
    return None


# ── Helpers ────────────────────────────────────────────────────────────────────

def card_display(code: str) -> str:
    """'Ah' → 'A♥' (no HTML)"""
    if not code or len(code) < 2:
        return "??"
    suit = CODE_TO_SUIT.get(code[1], "?")
    return f"{code[0]}{suit}"


def cards_line(codes: list[str]) -> str:
    return "  ".join(card_display(c) for c in codes)


def fmt_amount(amount: float) -> str:
    return f"{'+' if amount > 0 else ''}{amount:.1f}"


# ── Card picker ────────────────────────────────────────────────────────────────

def card_picker(key: str, label: str = "") -> str | None:
    """
    Interactive card picker. Returns card code like 'Ah' or None.
    Uses st.session_state keys prefixed with `key`.
    """
    rk, sk = f"{key}__r", f"{key}__s"
    if rk not in st.session_state:
        st.session_state[rk] = None
    if sk not in st.session_state:
        st.session_state[sk] = None

    if label:
        st.markdown(f"**{label}**")

    # Rank row 1: A K Q J T 9 8
    cols = st.columns(7)
    for i, rank in enumerate(RANKS[:7]):
        selected = st.session_state[rk] == rank
        if cols[i].button(rank, key=f"{key}__r_{rank}", use_container_width=True,
                          type="primary" if selected else "secondary"):
            st.session_state[rk] = rank
            st.session_state[sk] = None
            st.rerun()

    # Rank row 2: 7 6 5 4 3 2
    cols2 = st.columns(6)
    for i, rank in enumerate(RANKS[7:]):
        selected = st.session_state[rk] == rank
        if cols2[i].button(rank, key=f"{key}__r_{rank}", use_container_width=True,
                           type="primary" if selected else "secondary"):
            st.session_state[rk] = rank
            st.session_state[sk] = None
            st.rerun()

    # Suit row — only if rank chosen
    if st.session_state[rk]:
        cols3 = st.columns(4)
        for i, suit in enumerate(SUITS):
            selected = st.session_state[sk] == suit
            label_suit = f"{'🔴' if suit in RED_SUITS else '⚫'} {suit}"
            if cols3[i].button(suit, key=f"{key}__s_{suit}", use_container_width=True,
                               type="primary" if selected else "secondary"):
                st.session_state[sk] = suit
                st.rerun()

    r = st.session_state[rk]
    s = st.session_state[sk]
    if r and s:
        result = r + SUIT_TO_CODE[s]
        st.markdown(f"✅ **{card_display(result)}**")
        return result
    return None


def reset_card_picker(key: str):
    for suffix in ["__r", "__s"] + [f"__r_{rank}" for rank in RANKS] + [f"__s_{suit}" for suit in SUITS]:
        st.session_state.pop(f"{key}{suffix}", None)


# ── Action recorder ────────────────────────────────────────────────────────────

def action_recorder(actions: list, needs_amount: set, key: str, street_dict: dict):
    """Render action buttons and record them into street_dict['actions']."""
    existing = street_dict.setdefault("actions", [])

    if existing:
        st.markdown("**Actions:**")
        for i, a in enumerate(existing):
            amt_str = f" {a['amount']} BB" if a.get("amount") else ""
            c1, c2 = st.columns([5, 1])
            c1.markdown(f"• **{a['action']}**{amt_str}")
            if c2.button("✕", key=f"{key}_del_{i}"):
                existing.pop(i)
                st.rerun()
        st.markdown("---")

    pending_key = f"{key}_pending"
    amount_key = f"{key}_amount"

    if pending_key not in st.session_state:
        st.session_state[pending_key] = None
    if amount_key not in st.session_state:
        st.session_state[amount_key] = 2.5

    if not st.session_state[pending_key]:
        cols = st.columns(4)
        for i, action in enumerate(actions):
            if cols[i % 4].button(action, key=f"{key}_act_{action}", use_container_width=True):
                st.session_state[pending_key] = action
                st.rerun()
    else:
        pending = st.session_state[pending_key]
        st.markdown(f"**→ {pending}**")
        if pending in needs_amount:
            st.session_state[amount_key] = st.number_input(
                "Montant (BB)", min_value=0.0,
                value=float(st.session_state[amount_key]),
                step=0.5, key=f"{key}_amt_input"
            )

        c1, c2 = st.columns(2)
        if c1.button("✓ Confirmer", type="primary", use_container_width=True, key=f"{key}_confirm"):
            entry = {"action": pending}
            if pending in needs_amount:
                entry["amount"] = st.session_state[amount_key]
            existing.append(entry)
            st.session_state[pending_key] = None
            st.rerun()
        if c2.button("Annuler", use_container_width=True, key=f"{key}_cancel"):
            st.session_state[pending_key] = None
            st.rerun()


# ── Wizard steps ───────────────────────────────────────────────────────────────

def step_setup(hand: dict, session: dict):
    positions = POSITIONS_9MAX if session.get("table_type") == "9-max" else POSITIONS_6MAX
    current_pos = hand.get("position", positions[5])
    idx = positions.index(current_pos) if current_pos in positions else 0

    hand["position"] = st.selectbox("Ma position", positions, index=idx)
    hand["players_count"] = st.slider("Joueurs à la table", 2, 9, hand.get("players_count", 6))
    hand["effective_stack"] = st.number_input(
        "Mon stack (BB)", min_value=0.5,
        value=float(hand.get("effective_stack", session.get("current_stack", 100))),
        step=0.5
    )

    villain = hand.setdefault("villain", {})
    with st.expander("Villain (optionnel)"):
        villain["position"] = st.selectbox("Position villain", ["—"] + positions, key="vpos")
        villain["stack"] = st.number_input("Stack villain (BB)", min_value=0.0, value=float(villain.get("stack", 100)), step=0.5, key="vstk")
        villain["notes"] = st.text_input("Notes villain", value=villain.get("notes", ""), key="vnotes",
                                          placeholder="TAG, LAG, fish, nit…")

    if st.button("Suivant →", type="primary", use_container_width=True):
        st.session_state.hand_step = 1
        st.rerun()


def step_cards(hand: dict):
    c1, c2 = st.columns(2)
    with c1:
        card1 = card_picker("hero_c1", "Carte 1")
    with c2:
        card2 = card_picker("hero_c2", "Carte 2")

    if card1 and card2:
        hand["hero_cards"] = [card1, card2]
        st.success(f"Ta main : {card_display(card1)}  {card_display(card2)}")

    ready = bool(card1 and card2)
    if st.button("Suivant →", type="primary", use_container_width=True, disabled=not ready):
        st.session_state.hand_step = 2
        st.rerun()


def step_preflop(hand: dict):
    street = hand["streets"].setdefault("preflop", {})
    action_recorder(PF_ACTIONS, PF_NEEDS_AMOUNT, "pf", street)

    st.markdown("---")
    c1, c2 = st.columns(2)
    if c1.button("Fold / fin", use_container_width=True):
        street["folded_preflop"] = True
        st.session_state.hand_step = 6
        st.rerun()
    if c2.button("→ Flop", type="primary", use_container_width=True):
        st.session_state.hand_step = 3
        st.rerun()


def step_flop(hand: dict):
    st.markdown("**Board — Flop**")
    cols = st.columns(3)
    with cols[0]:
        f1 = card_picker("fl1", "F1")
    with cols[1]:
        f2 = card_picker("fl2", "F2")
    with cols[2]:
        f3 = card_picker("fl3", "F3")

    if f1 and f2 and f3:
        hand["streets"].setdefault("flop", {})["board"] = [f1, f2, f3]
        st.markdown(f"Flop : **{cards_line([f1,f2,f3])}**")
        st.markdown("---")
        action_recorder(POST_ACTIONS, POST_NEEDS_AMOUNT, "fl", hand["streets"]["flop"])

        c1, c2 = st.columns(2)
        if c1.button("Fold au flop", use_container_width=True):
            hand["streets"]["flop"]["folded"] = True
            st.session_state.hand_step = 6
            st.rerun()
        if c2.button("→ Turn", type="primary", use_container_width=True):
            st.session_state.hand_step = 4
            st.rerun()


def step_turn(hand: dict):
    flop_board = hand.get("streets", {}).get("flop", {}).get("board", [])
    if flop_board:
        st.markdown(f"Flop : **{cards_line(flop_board)}**")

    turn_card = card_picker("turn1", "Carte Turn")
    if turn_card:
        hand["streets"].setdefault("turn", {})["board"] = [turn_card]
        st.markdown(f"Turn : **{card_display(turn_card)}**")
        st.markdown("---")
        action_recorder(POST_ACTIONS, POST_NEEDS_AMOUNT, "tn", hand["streets"]["turn"])

        c1, c2 = st.columns(2)
        if c1.button("Fold au turn", use_container_width=True):
            hand["streets"]["turn"]["folded"] = True
            st.session_state.hand_step = 6
            st.rerun()
        if c2.button("→ River", type="primary", use_container_width=True):
            st.session_state.hand_step = 5
            st.rerun()


def step_river(hand: dict):
    board = (hand.get("streets", {}).get("flop", {}).get("board", []) +
             hand.get("streets", {}).get("turn", {}).get("board", []))
    if board:
        st.markdown(f"Board : **{cards_line(board)}**")

    river_card = card_picker("river1", "Carte River")
    if river_card:
        hand["streets"].setdefault("river", {})["board"] = [river_card]
        st.markdown(f"River : **{card_display(river_card)}**")
        st.markdown("---")
        action_recorder(POST_ACTIONS, POST_NEEDS_AMOUNT, "rv", hand["streets"]["river"])

        c1, c2 = st.columns(2)
        if c1.button("Fold à la river", use_container_width=True):
            hand["streets"]["river"]["folded"] = True
            st.session_state.hand_step = 6
            st.rerun()
        if c2.button("→ Résultat", type="primary", use_container_width=True):
            st.session_state.hand_step = 6
            st.rerun()


def step_result(hand: dict, session: dict, data: dict):
    outcome = st.radio("Issue", ["Gagné", "Perdu", "Break-even"], horizontal=True)
    amount = 0.0
    if outcome in ("Gagné", "Perdu"):
        raw = st.number_input("Montant (BB)", min_value=0.0, value=0.0, step=0.5)
        amount = raw if outcome == "Gagné" else -raw

    new_stack = hand.get("effective_stack", 100) + amount
    final_stack = st.number_input(
        "Stack final (BB)", min_value=0.0,
        value=float(new_stack), step=0.5
    )

    # Villain cards (showdown)
    with st.expander("Cartes villain au showdown (optionnel)"):
        vc1 = card_picker("vil_c1", "V carte 1")
        vc2 = card_picker("vil_c2", "V carte 2")
        if vc1 and vc2:
            hand.setdefault("villain", {})["cards"] = [vc1, vc2]

    hand["notes"] = st.text_area(
        "Notes / Réflexions", value=hand.get("notes", ""),
        placeholder="Bluff raté ? Villain tilté ? Mauvais call ?…",
        height=90
    )

    tags = st.multiselect(
        "Tags",
        ["Bluff", "Value", "Mauvaise décision", "Set-up", "Cooler", "Tilt", "Bonne ligne", "À revoir"],
        default=hand.get("tags", [])
    )
    hand["tags"] = tags
    hand["result"] = {"outcome": outcome, "amount": amount, "final_stack": final_stack}

    if st.button("💾 Enregistrer la main", type="primary", use_container_width=True):
        session["hands"].append(hand)
        session["current_stack"] = final_stack
        save_data(data)
        st.session_state.data = data

        # Clean card picker state
        picker_prefixes = ["hero_c1", "hero_c2", "fl1", "fl2", "fl3",
                           "turn1", "river1", "vil_c1", "vil_c2"]
        for prefix in picker_prefixes:
            reset_card_picker(prefix)
        for k in [k for k in st.session_state if k.endswith("_pending") or k.endswith("_amount")]:
            del st.session_state[k]

        st.session_state.page = "home"
        st.success("✅ Main enregistrée !")
        st.rerun()


# ── Pages ──────────────────────────────────────────────────────────────────────

def page_home():
    data = st.session_state.data
    session = active_session(data)

    st.title("🃏 Poker Hand Tracker")

    if session:
        blinds = session["blinds"]
        st.markdown(f"**Session** · {session['date'][:10]} · {blinds['sb']}/{blinds['bb']} · {session.get('table_type','6-max')}")

        hands = session.get("hands", [])
        profit = sum(h.get("result", {}).get("amount", 0) for h in hands)

        c1, c2, c3 = st.columns(3)
        c1.metric("Stack", f"{session.get('current_stack', session['buy_in']):.0f} BB")
        c2.metric("Mains", len(hands))
        c3.metric("P&L", f"{fmt_amount(profit)} BB")

        st.markdown("---")

        if st.button("➕  Nouvelle main", type="primary", use_container_width=True):
            st.session_state.current_hand = {
                "hand_id": str(uuid.uuid4()),
                "timestamp": datetime.now().isoformat(),
                "position": POSITIONS_6MAX[5],
                "players_count": 6,
                "hero_cards": [],
                "effective_stack": session.get("current_stack", session["buy_in"]),
                "streets": {},
                "result": {},
                "villain": {},
                "notes": "",
                "tags": [],
            }
            st.session_state.hand_step = 0
            st.session_state.page = "new_hand"
            st.rerun()

        c1, c2 = st.columns(2)
        if c1.button("📋 Historique", use_container_width=True):
            st.session_state.page = "history"
            st.rerun()
        if c2.button("📊 Stats", use_container_width=True):
            st.session_state.page = "stats"
            st.rerun()

        st.markdown("---")
        if st.button("🔴 Terminer la session", use_container_width=True):
            session["end_time"] = datetime.now().isoformat()
            save_data(data)
            st.session_state.data = data
            st.success("Session terminée.")
            st.rerun()
    else:
        st.info("Aucune session active.")

    with st.expander("🆕 Nouvelle session"):
        c1, c2 = st.columns(2)
        sb = c1.number_input("SB", min_value=1, value=1, step=1, key="ns_sb")
        bb = c2.number_input("BB", min_value=1, value=2, step=1, key="ns_bb")
        buy_in = st.number_input("Buy-in (BB)", min_value=1, value=100, step=10, key="ns_bi")
        table_type = st.selectbox("Format", ["6-max", "9-max"], key="ns_tt")
        location = st.text_input("Lieu (optionnel)", key="ns_loc", placeholder="Club Penthièvre, home game…")
        if st.button("▶ Démarrer", type="primary", use_container_width=True, key="ns_start"):
            new_session = {
                "session_id": str(uuid.uuid4()),
                "date": datetime.now().isoformat(),
                "game_type": "NLHE",
                "table_type": table_type,
                "blinds": {"sb": sb, "bb": bb},
                "buy_in": buy_in,
                "current_stack": buy_in,
                "location": location,
                "hands": [],
            }
            data["sessions"].append(new_session)
            save_data(data)
            st.session_state.data = data
            st.rerun()


def page_new_hand():
    step = st.session_state.hand_step
    hand = st.session_state.current_hand
    data = st.session_state.data
    session = active_session(data)

    # Header
    st.progress(step / (len(WIZARD_STEPS) - 1))
    st.markdown(f"**{WIZARD_STEPS[step]}** ({step+1}/{len(WIZARD_STEPS)})")

    if st.button("← Retour", key="wiz_back"):
        if step == 0:
            st.session_state.page = "home"
        else:
            st.session_state.hand_step -= 1
        st.rerun()

    st.markdown("---")

    if step == 0:
        step_setup(hand, session)
    elif step == 1:
        step_cards(hand)
    elif step == 2:
        step_preflop(hand)
    elif step == 3:
        step_flop(hand)
    elif step == 4:
        step_turn(hand)
    elif step == 5:
        step_river(hand)
    elif step == 6:
        step_result(hand, session, data)


def page_history():
    data = st.session_state.data

    if st.button("← Retour"):
        st.session_state.page = "home"
        st.rerun()

    st.title("📋 Historique")

    all_hands = [(s, h) for s in data["sessions"] for h in s.get("hands", [])]

    if not all_hands:
        st.info("Aucune main enregistrée.")
        return

    # Filters
    with st.expander("Filtres"):
        tag_filter = st.multiselect("Tags", ["Bluff", "Value", "Mauvaise décision", "Set-up",
                                             "Cooler", "Tilt", "Bonne ligne", "À revoir"])
        pos_filter = st.multiselect("Position", POSITIONS_6MAX + POSITIONS_9MAX)

    for session, hand in reversed(all_hands):
        tags = hand.get("tags", [])
        pos = hand.get("position", "?")
        if tag_filter and not any(t in tags for t in tag_filter):
            continue
        if pos_filter and pos not in pos_filter:
            continue

        cards = hand.get("hero_cards", [])
        cards_str = cards_line(cards) if cards else "??"
        result = hand.get("result", {})
        amount = result.get("amount", 0)
        icon = "🟢" if amount > 0 else "🔴" if amount < 0 else "⚪"
        ts = hand.get("timestamp", "")[:16].replace("T", " ")

        label = f"{icon} {cards_str} · {pos} · {fmt_amount(amount)} BB · {ts}"
        with st.expander(label):
            c1, c2, c3 = st.columns(3)
            c1.markdown(f"**Pos** {pos}")
            c2.markdown(f"**Stack** {hand.get('effective_stack')} BB")
            c3.markdown(f"**{hand.get('players_count')}** joueurs")

            # Full board
            board = (hand.get("streets", {}).get("flop", {}).get("board", []) +
                     hand.get("streets", {}).get("turn", {}).get("board", []) +
                     hand.get("streets", {}).get("river", {}).get("board", []))
            if board:
                st.markdown(f"**Board:** {cards_line(board)}")

            villain = hand.get("villain", {})
            if villain.get("cards"):
                st.markdown(f"**Villain:** {cards_line(villain['cards'])}")

            for street_name in ["preflop", "flop", "turn", "river"]:
                s = hand.get("streets", {}).get(street_name, {})
                acts = s.get("actions", [])
                if acts:
                    def fmt_act(a):
                        amt = f" ({a['amount']}BB)" if a.get("amount") else ""
                        return a["action"] + amt
                    acts_str = ", ".join(fmt_act(a) for a in acts)
                    pot = s.get("pot", 0)
                    pot_str = f" | pot {pot}BB" if pot else ""
                    st.markdown(f"**{street_name.capitalize()}:** {acts_str}{pot_str}")

            if tags:
                st.markdown("🏷 " + "  ".join(f"`{t}`" for t in tags))
            if hand.get("notes"):
                st.markdown(f"📝 *{hand['notes']}*")


def page_stats():
    data = st.session_state.data

    if st.button("← Retour"):
        st.session_state.page = "home"
        st.rerun()

    st.title("📊 Statistiques")

    all_hands = [h for s in data["sessions"] for h in s.get("hands", [])]
    n = len(all_hands)

    if not n:
        st.info("Aucune main enregistrée.")
        return

    # Core stats
    def has_pf_action(hand, actions):
        return any(a["action"] in actions
                   for a in hand.get("streets", {}).get("preflop", {}).get("actions", []))

    vpip = sum(1 for h in all_hands if has_pf_action(h, {"Limp", "Call", "Open", "3-bet", "4-bet", "Shove", "Call Shove"}))
    pfr = sum(1 for h in all_hands if has_pf_action(h, {"Open", "3-bet", "4-bet", "Shove"}))
    threebet = sum(1 for h in all_hands if has_pf_action(h, {"3-bet"}))
    total_profit = sum(h.get("result", {}).get("amount", 0) for h in all_hands)
    bb_per_100 = total_profit / n * 100

    c1, c2 = st.columns(2)
    c1.metric("Mains", n)
    c2.metric("P&L total", f"{fmt_amount(total_profit)} BB")

    c3, c4 = st.columns(2)
    c3.metric("VPIP", f"{vpip/n*100:.1f}%")
    c4.metric("PFR", f"{pfr/n*100:.1f}%")

    c5, c6 = st.columns(2)
    c5.metric("3-bet %", f"{threebet/n*100:.1f}%")
    c6.metric("BB / 100", f"{bb_per_100:.1f}")

    # By position
    st.markdown("---")
    st.markdown("### Par position")
    pos_data: dict[str, dict] = {}
    for h in all_hands:
        p = h.get("position", "?")
        pos_data.setdefault(p, {"n": 0, "profit": 0})
        pos_data[p]["n"] += 1
        pos_data[p]["profit"] += h.get("result", {}).get("amount", 0)

    order = [p for p in POSITIONS_6MAX + POSITIONS_9MAX if p in pos_data]
    order += [p for p in pos_data if p not in order]
    for pos in order:
        d = pos_data[pos]
        profit = d["profit"]
        bb100 = profit / d["n"] * 100
        st.markdown(f"**{pos}** — {d['n']} mains · {fmt_amount(profit)} BB · {fmt_amount(bb100)} BB/100")

    # Tags
    st.markdown("---")
    st.markdown("### Tags fréquents")
    tag_count: dict[str, int] = {}
    for h in all_hands:
        for t in h.get("tags", []):
            tag_count[t] = tag_count.get(t, 0) + 1
    if tag_count:
        for tag, count in sorted(tag_count.items(), key=lambda x: -x[1]):
            st.markdown(f"🏷 **{tag}** — {count}×")

    # Export
    st.markdown("---")
    st.download_button(
        "📥 Exporter JSON",
        data=json.dumps(data, indent=2, ensure_ascii=False),
        file_name=f"poker_hands_{datetime.now().strftime('%Y%m%d')}.json",
        mime="application/json",
        use_container_width=True,
    )


# ── Init & router ──────────────────────────────────────────────────────────────

def init():
    if "page" not in st.session_state:
        st.session_state.page = "home"
    if "data" not in st.session_state:
        st.session_state.data = load_data()
    if "hand_step" not in st.session_state:
        st.session_state.hand_step = 0
    if "current_hand" not in st.session_state:
        st.session_state.current_hand = {}


def main():
    init()
    page = st.session_state.page

    if page == "home":
        page_home()
    elif page == "new_hand":
        page_new_hand()
    elif page == "history":
        page_history()
    elif page == "stats":
        page_stats()


main()

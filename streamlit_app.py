"""ProtocolGuard Streamlit Web Interface.

Integrates the formal automata verification pipeline (DFA -> ProductAutomaton
-> ReachabilityAnalyzer -> DeadlockDetector -> ProtocolVerifier) and the
CommunicationProtocol simulator into an interactive dashboard.

Run:
    streamlit run streamlit_app.py
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.dfa import DFA, DFAError
from core.product_automata import GlobalState
from core.protocol import CommunicationProtocol, ProtocolError
from core.verifier import ProtocolVerifier, VerificationReport, VerifierError
from frontend.report_utils import (
    build_dfa_from_inputs,
    build_participant_specs,
    format_global_state,
    parse_csv_items,
    serialize_report_to_json,
)
from frontend.scenarios import (
    build_deadlock_failure_scenario,
    build_deadlock_free_scenario,
)
from frontend.visualizer import (
    has_networkx_matplotlib,
    render_dfa_svg,
    render_product_matplotlib,
    render_product_svg,
)


def _apply_scenario(
    scenario_name: str,
    participants: List[DFA],
    proto: CommunicationProtocol,
) -> None:
    """Load a scenario into session state and run ProtocolVerifier."""
    st.session_state["active_scenario"] = scenario_name
    st.session_state["participants"] = participants
    st.session_state["participant_specs"] = build_participant_specs(participants)
    st.session_state["comm_protocol"] = proto
    st.session_state["include_simulation"] = True

    verifier = ProtocolVerifier(
        participants,
        communication_protocol=proto,
        name=scenario_name,
    )
    st.session_state["verifier"] = verifier
    st.session_state["report"] = verifier.verify()
    st.session_state["last_error"] = None


def _init_session_state() -> None:
    """Initialize Streamlit session state with Scenario A on first load."""
    if "participants" not in st.session_state:
        name, participants, proto = build_deadlock_free_scenario()
        _apply_scenario(name, participants, proto)


def _run_verification(include_simulation: bool) -> None:
    """Execute ProtocolVerifier on current session participants & simulation."""
    participants: List[DFA] = st.session_state.get("participants", [])
    proto: Optional[CommunicationProtocol] = (
        st.session_state.get("comm_protocol") if include_simulation else None
    )
    scenario_name = st.session_state.get("active_scenario", "CustomProtocol")
    try:
        verifier = ProtocolVerifier(
            participants,
            communication_protocol=proto,
            name=scenario_name,
        )
        report = verifier.verify()
        st.session_state["verifier"] = verifier
        st.session_state["report"] = report
        st.session_state["last_error"] = None
    except (VerifierError, DFAError, ProtocolError, ValueError) as exc:
        st.session_state["last_error"] = str(exc)


def _render_sidebar() -> None:
    """Render scenario presets and quick actions in the sidebar."""
    st.sidebar.title("ProtocolGuard")
    st.sidebar.caption(
        "Formal Communication Protocol Verification & Deadlock Detection"
    )
    st.sidebar.divider()
    st.sidebar.subheader("Demonstration Scenarios")

    if st.sidebar.button(
        "Load Scenario A: Deadlock-Free",
        use_container_width=True,
        type="primary",
    ):
        name, participants, proto = build_deadlock_free_scenario()
        _apply_scenario(name, participants, proto)
        st.rerun()

    if st.sidebar.button(
        "Load Scenario B: Deadlock & Failure",
        use_container_width=True,
    ):
        name, participants, proto = build_deadlock_failure_scenario()
        _apply_scenario(name, participants, proto)
        st.rerun()

    st.sidebar.divider()
    report: Optional[VerificationReport] = st.session_state.get("report")
    if report is not None:
        st.sidebar.markdown(f"**Active Run:** `{report.name}`")
        st.sidebar.markdown(f"**Status:** `{report.verification_status}`")
        st.sidebar.markdown(
            f"**Simulation Attached:** `{'Yes' if report.simulation_included else 'No'}`"
        )


def _render_dashboard() -> None:
    """Section 1: Overview dashboard and top-level metrics."""
    st.subheader("System Overview")
    st.write(
        "ProtocolGuard verifies communicating systems by composing participant "
        "DFAs into an asynchronous interleaving `ProductAutomaton`, exploring "
        "states with BFS `ReachabilityAnalyzer`, detecting terminal traps with "
        "`DeadlockDetector`, and integrating `CommunicationProtocol` simulation "
        "results via `ProtocolVerifier`."
    )

    if st.session_state.get("last_error"):
        st.error(f"Verification Error: {st.session_state['last_error']}")

    report: Optional[VerificationReport] = st.session_state.get("report")
    if report is None:
        st.info("Configure participants and click **Run Formal Verification**.")
        return

    if report.passed:
        st.success(f"Verification Status: {report.verification_status}")
    else:
        st.error(f"Verification Status: {report.verification_status}")

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Status", report.verification_status)
    c2.metric("Participants", report.num_participants)
    c3.metric("Total States", report.total_possible_states)
    c4.metric("Reachable States", report.total_reachable_states)
    c5.metric("Unreachable States", report.total_unreachable_states)
    c6.metric("Deadlocks", len(report.deadlock_states))

    col_left, col_right = st.columns(2)
    with col_left:
        st.markdown("#### Formal Automata Summary")
        st.write(
            {
                "Initial Global State": format_global_state(report.initial_state),
                "Deadlock-Free": report.deadlock_free,
                "Participants": list(report.participant_names),
            }
        )
    with col_right:
        st.markdown("#### Communication Simulation Summary")
        if not report.simulation_included:
            st.info(
                "No CommunicationProtocol simulation attached to this run. "
                "Attach it in the Verification tab to include simulation metrics."
            )
        else:
            st.write(
                {
                    "Communication Valid": report.communication_valid,
                    "Completed Cleanly": report.communication_completed,
                    "Auth Violations": len(report.authentication_violations),
                    "Timeout Events": len(report.timeout_events),
                    "Retransmissions": len(report.retransmission_attempts),
                    "Failed Communications": len(report.failed_communications),
                }
            )


def _render_protocol_configuration() -> None:
    """Section 2: Interactive multi-participant DFA builder and validator."""
    st.subheader("Participant DFA Configuration")
    st.caption(
        "Define each participant as DFA = (Q, Sigma, delta, q0, F). "
        "Enter transitions one per line using `source, symbol -> destination`."
    )

    specs: List[Dict[str, Any]] = st.session_state["participant_specs"]

    col_add, col_info = st.columns([1, 3])
    if col_add.button("Add Participant"):
        idx = len(specs) + 1
        specs.append(
            {
                "name": f"Participant{idx}",
                "states_text": "q0, q1",
                "alphabet_text": "msg",
                "initial_state": "q0",
                "accepting_states": ["q1"],
                "transitions_text": "q0, msg -> q1",
            }
        )
        st.rerun()

    updated_specs: List[Dict[str, Any]] = []
    remove_index: Optional[int] = None

    for idx, spec in enumerate(specs):
        with st.expander(
            f"Participant {idx + 1}: {spec.get('name', f'P{idx + 1}')}",
            expanded=(idx < 2),
        ):
            top_l, top_r = st.columns([4, 1])
            name = top_l.text_input(
                "Participant Name",
                value=spec["name"],
                key=f"p_name_{idx}",
            )
            if len(specs) > 1 and top_r.button(
                "Remove", key=f"p_remove_{idx}"
            ):
                remove_index = idx

            col_s, col_a = st.columns(2)
            states_text = col_s.text_input(
                "States (comma-separated)",
                value=spec["states_text"],
                key=f"p_states_{idx}",
            )
            alphabet_text = col_a.text_input(
                "Input Alphabet Symbols (comma-separated)",
                value=spec["alphabet_text"],
                key=f"p_alpha_{idx}",
            )

            parsed_states = parse_csv_items(states_text)
            col_init, col_acc = st.columns(2)
            if parsed_states:
                default_init = (
                    spec["initial_state"]
                    if spec["initial_state"] in parsed_states
                    else parsed_states[0]
                )
                initial_state = col_init.selectbox(
                    "Initial State",
                    options=parsed_states,
                    index=parsed_states.index(default_init),
                    key=f"p_init_{idx}",
                )
                default_acc = [
                    s for s in spec.get("accepting_states", []) if s in parsed_states
                ]
                accepting_states = col_acc.multiselect(
                    "Accepting States",
                    options=parsed_states,
                    default=default_acc,
                    key=f"p_acc_{idx}",
                )
            else:
                initial_state = col_init.text_input(
                    "Initial State",
                    value=spec.get("initial_state", ""),
                    key=f"p_init_txt_{idx}",
                )
                accepting_states = []

            transitions_text = st.text_area(
                "Transitions (`source, symbol -> destination`)",
                value=spec["transitions_text"],
                height=110,
                key=f"p_trans_{idx}",
            )

            updated_specs.append(
                {
                    "name": name,
                    "states_text": states_text,
                    "alphabet_text": alphabet_text,
                    "initial_state": initial_state,
                    "accepting_states": accepting_states,
                    "transitions_text": transitions_text,
                }
            )

    if remove_index is not None:
        specs.pop(remove_index)
        st.rerun()

    if st.button("Validate & Save Configuration", type="primary"):
        validated_dfas: List[DFA] = []
        errors: List[str] = []
        for idx, spec in enumerate(updated_specs):
            try:
                dfa = build_dfa_from_inputs(
                    name=spec["name"],
                    states_text=spec["states_text"],
                    alphabet_text=spec["alphabet_text"],
                    initial_state=spec["initial_state"],
                    accepting_states=spec["accepting_states"],
                    transitions_text=spec["transitions_text"],
                )
                validated_dfas.append(dfa)
            except (DFAError, ValueError) as exc:
                errors.append(f"Participant {idx + 1} ({spec['name']}): {exc}")

        st.session_state["participant_specs"] = updated_specs
        if errors:
            for err in errors:
                st.error(err)
        else:
            st.session_state["participants"] = validated_dfas
            st.session_state["active_scenario"] = "Custom Configuration"
            _run_verification(
                include_simulation=st.session_state.get("include_simulation", False)
            )
            st.success(
                f"Validated {len(validated_dfas)} participant DFA(s) and updated verification."
            )


def _render_communication_simulation() -> None:
    """Section 3: Interactive CommunicationProtocol simulator."""
    st.subheader("Communication Protocol Simulator")
    proto: CommunicationProtocol = st.session_state["comm_protocol"]

    with st.expander("Simulation Parameters & Reset", expanded=False):
        c1, c2, c3 = st.columns([1, 1, 1])
        timeout_limit = c1.number_input(
            "Timeout Limit (ticks)",
            min_value=1,
            max_value=20,
            value=proto.timeout_limit,
            step=1,
        )
        max_retries = c2.number_input(
            "Max Retries",
            min_value=0,
            max_value=10,
            value=proto.max_retries,
            step=1,
        )
        if c3.button("Reset Empty Simulation", use_container_width=True):
            st.session_state["comm_protocol"] = CommunicationProtocol(
                timeout_limit=int(timeout_limit),
                max_retries=int(max_retries),
                name="InteractiveSimulation",
            )
            st.rerun()

    col_reg_s, col_reg_r = st.columns(2)
    with col_reg_s:
        st.markdown("##### Register Sender")
        new_s_id = st.text_input("Sender ID", value="sender_1", key="sim_new_s_id")
        new_s_cred = st.text_input(
            "Credential", value="secret", type="password", key="sim_new_s_cred"
        )
        if st.button("Add Sender"):
            try:
                proto.register_sender(new_s_id, new_s_cred)
                st.success(f"Registered sender `{new_s_id}`.")
            except ProtocolError as exc:
                st.error(str(exc))

    with col_reg_r:
        st.markdown("##### Register Receiver")
        new_r_id = st.text_input("Receiver ID", value="receiver_1", key="sim_new_r_id")
        if st.button("Add Receiver"):
            try:
                proto.register_receiver(new_r_id)
                st.success(f"Registered receiver `{new_r_id}`.")
            except ProtocolError as exc:
                st.error(str(exc))

    sender_ids = list(proto.senders.keys())
    receiver_ids = list(proto.receivers.keys())

    st.divider()
    col_auth, col_send, col_retry = st.columns(3)

    with col_auth:
        st.markdown("##### 1. Authenticate")
        if sender_ids:
            auth_sender = st.selectbox("Sender", sender_ids, key="sim_auth_s")
            auth_cred = st.text_input(
                "Provided Credential", value="", key="sim_auth_cred"
            )
            if st.button("Authenticate Sender", use_container_width=True):
                ok = proto.authenticate(auth_sender, auth_cred)
                if ok:
                    st.success(f"`{auth_sender}` authenticated.")
                else:
                    st.error(f"Authentication failed for `{auth_sender}`.")
        else:
            st.info("Register a sender first.")

    with col_send:
        st.markdown("##### 2. Send Message")
        if sender_ids and receiver_ids:
            s_id = st.selectbox("From Sender", sender_ids, key="sim_send_s")
            r_id = st.selectbox("To Receiver", receiver_ids, key="sim_send_r")
            msg_id = st.text_input("Message ID", value="msg-100", key="sim_msg_id")
            payload = st.text_input("Payload", value="DATA", key="sim_payload")
            deliver_msg = st.checkbox(
                "Deliver Message", value=True, key="sim_deliv_msg"
            )
            deliver_ack = st.checkbox(
                "Deliver ACK", value=True, key="sim_deliv_ack"
            )
            if st.button("Send Message", use_container_width=True):
                try:
                    initiated = proto.send_message(
                        s_id,
                        r_id,
                        msg_id,
                        payload,
                        deliver_message=deliver_msg,
                        deliver_ack=deliver_ack,
                    )
                    if initiated:
                        st.success(f"Transmission `{msg_id}` processed.")
                    else:
                        st.warning(
                            f"Transmission `{msg_id}` rejected (see Event Log)."
                        )
                except ProtocolError as exc:
                    st.error(str(exc))
        else:
            st.info("Register at least one sender and receiver.")

    with col_retry:
        st.markdown("##### 3. Timeouts & Retransmission")
        tick_steps = st.number_input(
            "Logical Ticks", min_value=1, max_value=10, value=1, key="sim_ticks"
        )
        if st.button("Advance Time (tick)", use_container_width=True):
            timeouts = proto.tick(int(tick_steps))
            if timeouts:
                st.warning(f"{len(timeouts)} timeout(s) triggered.")
            else:
                st.info("Time advanced; no timeouts triggered.")

        if sender_ids:
            rt_sender = st.selectbox(
                "Retransmit Sender", sender_ids, key="sim_rt_s"
            )
            rt_msg = st.text_input(
                "Retransmit Message ID", value="msg-100", key="sim_rt_msg"
            )
            rt_deliv_msg = st.checkbox(
                "Deliver Retry Msg", value=True, key="sim_rt_dm"
            )
            rt_deliv_ack = st.checkbox(
                "Deliver Retry ACK", value=True, key="sim_rt_da"
            )
            if st.button("Retransmit Message", use_container_width=True):
                try:
                    ok = proto.retransmit(
                        rt_sender,
                        rt_msg,
                        deliver_message=rt_deliv_msg,
                        deliver_ack=rt_deliv_ack,
                    )
                    if ok:
                        st.success(f"Retransmitted `{rt_msg}`.")
                    else:
                        st.warning(
                            f"Retransmission of `{rt_msg}` rejected or failed."
                        )
                except ProtocolError as exc:
                    st.error(str(exc))

    st.divider()
    st.markdown("##### Participant & Event Status")
    col_s_tbl, col_r_tbl = st.columns(2)
    with col_s_tbl:
        st.markdown("**Senders**")
        if proto.senders:
            st.dataframe(
                [
                    {
                        "Sender": s.sender_id,
                        "Authenticated": s.authenticated,
                        "Sent": len(s.sent_message_ids),
                        "Acked": len(s.acknowledged_message_ids),
                        "Failed": len(s.failed_message_ids),
                    }
                    for s in proto.senders.values()
                ],
                use_container_width=True,
                hide_index=True,
            )
    with col_r_tbl:
        st.markdown("**Receivers**")
        if proto.receivers:
            st.dataframe(
                [
                    {
                        "Receiver": r.receiver_id,
                        "Unique Received": len(r.received_messages),
                        "Duplicates Ignored": len(r.duplicate_deliveries),
                    }
                    for r in proto.receivers.values()
                ],
                use_container_width=True,
                hide_index=True,
            )

    events = proto.get_event_log()
    st.markdown(f"**Chronological Event Log ({len(events)} events)**")
    if events:
        st.dataframe(
            [
                {
                    "Step": e.step,
                    "Event": e.event_type.value,
                    "Sender": e.sender_id or "-",
                    "Receiver": e.receiver_id or "-",
                    "Message": e.message_id or "-",
                    "Attempt": e.attempt if e.attempt is not None else "-",
                    "Status": e.status,
                    "Details": e.details,
                }
                for e in events
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No simulation events recorded yet.")


def _render_verification() -> None:
    """Section 4: Formal verification execution and detailed findings."""
    st.subheader("Formal Protocol Verification")

    include_sim = st.checkbox(
        "Include Communication Simulation results in verification",
        value=st.session_state.get("include_simulation", True),
        key="include_sim_checkbox",
    )
    st.session_state["include_simulation"] = include_sim

    if st.button("Run Formal Verification", type="primary"):
        _run_verification(include_simulation=include_sim)

    if st.session_state.get("last_error"):
        st.error(f"Verification Error: {st.session_state['last_error']}")
        return

    report: Optional[VerificationReport] = st.session_state.get("report")
    verifier: Optional[ProtocolVerifier] = st.session_state.get("verifier")
    if report is None or verifier is None:
        st.info("Click **Run Formal Verification** to analyze the protocol.")
        return

    if report.passed:
        st.success(f"Verification Passed: `{report.verification_status}`")
    else:
        st.error(f"Verification Failed: `{report.verification_status}`")

    col_r, col_u = st.columns(2)
    with col_r:
        st.markdown(f"**Reachable States ({report.total_reachable_states})**")
        st.dataframe(
            [
                {
                    "Global State": format_global_state(s),
                    "Accepting": verifier.product_automaton.is_accepting(s),
                    "Deadlocked": s in report.deadlock_states,
                }
                for s in sorted(report.reachable_states, key=format_global_state)
            ],
            use_container_width=True,
            hide_index=True,
        )
    with col_u:
        st.markdown(f"**Unreachable States ({report.total_unreachable_states})**")
        if report.unreachable_states:
            st.dataframe(
                [
                    {"Global State": format_global_state(s)}
                    for s in sorted(report.unreachable_states, key=format_global_state)
                ],
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.success("All Cartesian-product global states are reachable.")

    st.divider()
    st.markdown(f"**Detected Deadlocks ({len(report.deadlock_states)})**")
    if report.deadlock_states:
        for detail in report.deadlock_details:
            state_str = format_global_state(detail["global_state"])
            with st.expander(f"Deadlock at {state_str}", expanded=True):
                st.error(detail["reason"])
                st.dataframe(
                    [
                        {
                            "Index": p["index"],
                            "Participant": p["name"],
                            "Local State": str(p["state"]),
                            "Local Accepting": p["is_accepting"],
                            "Status": p["status"],
                        }
                        for p in detail["participants"]
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
                trace = detail.get("trace") or []
                if trace:
                    trace_str = " -> ".join(
                        f"[P{step.participant_index}: {step.symbol} -> "
                        f"{format_global_state(step.next_state)}]"
                        for step in trace
                    )
                    st.markdown(f"**Counterexample Trace:** `{trace_str}`")
    else:
        st.success("No reachable deadlock states detected.")

    st.divider()
    st.markdown("**Shortest-Path Reachability Query**")
    all_states = sorted(
        report.reachable_states | report.unreachable_states,
        key=format_global_state,
    )
    if all_states:
        selected_state: GlobalState = st.selectbox(
            "Target Global State",
            options=all_states,
            format_func=format_global_state,
            key="verify_target_state",
        )
        path = verifier.get_shortest_path(selected_state)
        if path is None:
            st.warning(
                f"Target {format_global_state(selected_state)} is unreachable."
            )
        elif not path:
            st.info(
                f"Target {format_global_state(selected_state)} is the initial state (0 steps)."
            )
        else:
            formatted = " -> ".join(
                f"P{step.participant_index}({step.symbol}) -> "
                f"{format_global_state(step.next_state)}"
                for step in path
            )
            st.success(f"Shortest path ({len(path)} steps): `{formatted}`")


def _render_visualization() -> None:
    """Section 5: Visual state diagrams for DFAs and the ProductAutomaton."""
    st.subheader("State Machine & Product Automaton Visualization")
    st.markdown(
        "**Legend:** "
        ":blue[Blue] = Reachable | "
        ":green[Green Double-Ring] = Accepting | "
        ":red[Red Bold] = Deadlock | "
        "Dashed Gray = Unreachable"
    )

    participants: List[DFA] = st.session_state.get("participants", [])
    verifier: Optional[ProtocolVerifier] = st.session_state.get("verifier")
    report: Optional[VerificationReport] = st.session_state.get("report")

    if not participants:
        st.info("No participants configured.")
        return

    st.markdown("#### Participant DFAs")
    selected_name = st.selectbox(
        "Select Participant DFA",
        options=[f"{i}: {p.name}" for i, p in enumerate(participants)],
        key="viz_dfa_select",
    )
    p_idx = int(selected_name.split(":", maxsplit=1)[0])
    dfa_svg = render_dfa_svg(participants[p_idx])
    st.markdown(dfa_svg, unsafe_allow_html=True)

    st.divider()
    st.markdown("#### Product Automaton Global State Graph")
    if verifier is None or report is None:
        st.info("Run formal verification to visualize the Product Automaton.")
        return

    show_unreachable = st.checkbox(
        "Include Unreachable Global States",
        value=(report.total_possible_states <= 24),
        key="viz_show_unreach",
    )

    use_mpl = False
    if has_networkx_matplotlib():
        use_mpl = st.checkbox(
            "Use NetworkX + Matplotlib Renderer",
            value=False,
            key="viz_use_mpl",
        )

    transition_graph = verifier.get_transition_graph()
    if use_mpl:
        fig = render_product_matplotlib(
            verifier.product_automaton,
            transition_graph,
            report,
            include_unreachable=show_unreachable,
        )
        st.pyplot(fig)
    else:
        product_svg = render_product_svg(
            verifier.product_automaton,
            transition_graph,
            report,
            include_unreachable=show_unreachable,
        )
        st.markdown(product_svg, unsafe_allow_html=True)


def _render_report() -> None:
    """Section 6: Structured VerificationReport display & JSON download."""
    st.subheader("Verification Report")
    report: Optional[VerificationReport] = st.session_state.get("report")
    if report is None:
        st.info("Run formal verification to generate a report.")
        return

    report_json = serialize_report_to_json(report)
    st.download_button(
        label="Download Verification Report (JSON)",
        data=report_json,
        file_name="protocolguard_verification_report.json",
        mime="application/json",
        type="primary",
    )

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("#### Formal Verification Metrics")
        st.write(
            {
                "name": report.name,
                "verification_status": report.verification_status,
                "passed": report.passed,
                "num_participants": report.num_participants,
                "total_possible_states": report.total_possible_states,
                "total_reachable_states": report.total_reachable_states,
                "total_unreachable_states": report.total_unreachable_states,
                "deadlock_free": report.deadlock_free,
                "deadlock_states": [
                    format_global_state(s) for s in report.deadlock_states
                ],
            }
        )
    with col_b:
        st.markdown("#### Communication Protocol Metrics")
        st.write(
            {
                "simulation_included": report.simulation_included,
                "communication_valid": report.communication_valid,
                "communication_completed": report.communication_completed,
                "authentication_violations": len(report.authentication_violations),
                "invalid_sequences": len(report.invalid_sequences),
                "timeout_events": len(report.timeout_events),
                "retransmission_attempts": len(report.retransmission_attempts),
                "failed_communications": list(report.failed_communications),
                "pending_communications": list(report.pending_communications),
            }
        )

    with st.expander("Full JSON Report", expanded=False):
        st.code(report_json, language="json")


def main() -> None:
    """Entry point for the ProtocolGuard Streamlit dashboard."""
    st.set_page_config(
        page_title="ProtocolGuard – Formal Protocol Verification",
        layout="wide",
    )
    _init_session_state()
    _render_sidebar()

    st.title("ProtocolGuard")
    st.caption(
        "Formal Communication Protocol Verification, Reachability Analysis & "
        "Deadlock Detection"
    )

    tabs = st.tabs(
        [
            "1. Dashboard",
            "2. Protocol Configuration",
            "3. Communication Simulation",
            "4. Verification",
            "5. State Visualization",
            "6. Verification Report",
        ]
    )
    with tabs[0]:
        _render_dashboard()
    with tabs[1]:
        _render_protocol_configuration()
    with tabs[2]:
        _render_communication_simulation()
    with tabs[3]:
        _render_verification()
    with tabs[4]:
        _render_visualization()
    with tabs[5]:
        _render_report()


if __name__ == "__main__":
    main()

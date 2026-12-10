from src.bot.dialogs import Dialogs, Line, LineText
from src.bot.services.battle import BattleFinished, MobOutcome
from src.bot.services.battle_engine.core import CombatAction, CombatState, RoundResult
from src.bot.services.battle_sessions import BattleSession
from src.bot.services.dialog import DialogService


def battle_screen(
    dialogs: DialogService,
    language: str,
    session: BattleSession,
    *,
    round_result: RoundResult | None = None,
    waiting: bool = False,
    finished: BattleFinished | None = None,
) -> str:
    def text(line: Line) -> str:
        return dialogs.text(line, language)

    state_a = _fighter_status(
        text, session.battle.fighter_a, session.battle.fighter_a.fighter.name
    )
    state_b = _fighter_status(
        text, session.battle.fighter_b, session.battle.fighter_b.fighter.name
    )
    round_log = _round_log(text, session, round_result)
    intent = (
        text(Dialogs.fight.intent.none())
        if finished is not None
        else _mob_intent(text, session)
    )
    prompt = (
        text(Dialogs.fight.waiting())
        if waiting
        else text(Dialogs.fight.choose_action())
    )

    if finished is not None:
        prompt = _finish_text(text, session, finished)

    return text(
        Dialogs.fight.screen(
            round=session.battle.round_number + (0 if finished else 1),
            state_a=state_a,
            state_b=state_b,
            round_log=round_log,
            intent=intent,
            prompt=prompt,
        )
    )


def _fighter_status(text: LineText, state: CombatState, name: str) -> str:
    line = text(
        Dialogs.fight.status(
            name=name,
            hp=round(state.hp),
            max_hp=state.max_health,
            posture=round(state.posture),
            hunger=state.hunger,
        )
    )
    if state.broken:
        line += "\n" + text(Dialogs.fight.broken(name=name))
    if state.wounded:
        line += "\n" + text(Dialogs.fight.wounded(name=name))
    if state.hunger <= 15:
        line += "\n" + text(Dialogs.fight.hunger_frenzy(name=name))
    return line


def _round_log(
    text: LineText, session: BattleSession, result: RoundResult | None
) -> str:
    if result is None:
        return text(Dialogs.fight.log.empty())
    name_a = session.battle.fighter_a.fighter.name
    name_b = session.battle.fighter_b.fighter.name
    actions = text(
        Dialogs.fight.log.actions(
            name_a=name_a,
            action_a=_action_name(text, result.action_a),
            name_b=name_b,
            action_b=_action_name(text, result.action_b),
        )
    )
    impact = text(
        Dialogs.fight.log.impact(
            hp_a=round(result.hp_damage_a),
            posture_a=round(result.posture_damage_a),
            healed_a=round(result.healed_a),
            hp_b=round(result.hp_damage_b),
            posture_b=round(result.posture_damage_b),
            healed_b=round(result.healed_b),
        )
    )
    return (
        text(Dialogs.fight.log.round(number=result.number))
        + "\n"
        + actions
        + "\n"
        + impact
    )


def _mob_intent(text: LineText, session: BattleSession) -> str:
    if session.mode != "mob" or session.mob_intent is None:
        return text(Dialogs.fight.intent.none())
    return text(
        Dialogs.fight.intent.mob(
            action=_action_name(text, session.mob_intent.action)
        )
    )


def _finish_text(
    text: LineText, session: BattleSession, finished: BattleFinished
) -> str:
    if finished.mode == "mob":
        outcome = finished.mob_outcome
        if outcome is None:
            return text(Dialogs.fight.result.draw())
        if session.continuation == "eat_human":
            if outcome.winner == "a":
                return text(
                    Dialogs.eat_human.ambush.won(
                        rewards=_mob_rewards(text, outcome)
                    )
                )
            if outcome.winner == "b":
                return text(Dialogs.eat_human.ambush.lost())
            return text(Dialogs.eat_human.ambush.draw())
        return _mob_result(text, outcome)

    if finished.winner_telegram_id is None:
        return text(Dialogs.fight.result.draw())
    winner = next(
        state.fighter.name
        for state, telegram_id in zip(
            (session.battle.fighter_a, session.battle.fighter_b),
            session.participant_ids,
            strict=True,
        )
        if telegram_id == finished.winner_telegram_id
    )
    return text(Dialogs.fight.result.winner(name=winner))


def _mob_result(text: LineText, outcome: MobOutcome) -> str:
    if outcome.winner == "a":
        result = text(Dialogs.mob.summary(
            outcome=_mob_rewards(text, outcome),
            total=outcome.score.total,
            wins=outcome.score.wins,
            losses=outcome.score.losses,
        ))
    elif outcome.winner == "b":
        result = text(
            Dialogs.mob.summary(
                outcome=text(Dialogs.mob.lost()),
                total=outcome.score.total,
                wins=outcome.score.wins,
                losses=outcome.score.losses,
            )
        )
    else:
        result = text(
            Dialogs.mob.summary(
                outcome=text(Dialogs.mob.draw()),
                total=outcome.score.total,
                wins=outcome.score.wins,
                losses=outcome.score.losses,
            )
        )
    return result


def _mob_rewards(text: LineText, outcome: MobOutcome) -> str:
    rewards = text(
        Dialogs.mob.rewards(
            progress=f"{outcome.reward_level_progress or 0:.2f}",
            cheston=outcome.reward_cheston or 0,
        )
    )
    if outcome.reward_rc:
        rewards += "\n" + text(Dialogs.mob.rc_found(rc=outcome.reward_rc))
    return rewards


def _action_name(text: LineText, action: CombatAction) -> str:
    phrases = {
        CombatAction.QUICK_STRIKE: Dialogs.fight.action_names.quick_strike,
        CombatAction.PARRY: Dialogs.fight.action_names.parry,
        CombatAction.CRUSHING_BLOW: Dialogs.fight.action_names.crushing_blow,
        CombatAction.CONCENTRATE: Dialogs.fight.action_names.concentrate,
    }
    return text(phrases[action]())


__all__ = ["battle_screen"]

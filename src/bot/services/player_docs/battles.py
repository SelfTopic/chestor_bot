"""Combat questions in /help that didn't match a heading or section."""

import re

# These questions concern an existing fight or its outcome, not starting one.
_OTHER = re.compile(
    r"\b(?:не\b|отклон|после\b|работает|выйти|выход|покинуть|лимит|сколько|когда|почему|"
    r"законч|как (?:идет|проходит|устроен)|итог|отмен|отказ|правил|результат|истори|лог\b|"
    r"проигр|награда|побед|кулдаун|часто|cancel|leave|decline|after|why|when|cooldown|not\b)"
)
_DUEL = re.compile(r"\b(?:дуэл|пвп\b|pvp\b|поедин|1 на 1\b|один на один|1[хxv]1\b|duel\b)")
_PVE = re.compile(r"\b(?:пве|pve)\b")
_MOB = re.compile(r"\b(?:моб(?:а|ов|ы|ом|ами|у|е)?\b|монстр|чудовищ|mobs?\b|monster)")
_PLAYER = re.compile(r"@|\b(?:игрок|друг(?:а|ом|у)?\b|человек|соперник|товарищ|friend|player)")
_ACTION = re.compile(
    r"\b(?:(?:по|с)?дра(?:ть|к|ца\b)|потасов|сраж|сраз|бой\b|боя\b|биться|побить|бить\b|атак|"
    r"напасть|напад|помахат|подер(?:ем|усь|ешь|ет|ут|ись)|дерусь|вызва(?:ть|л) (?:@|игрок|человек|друга|на бой)|"
    r"ударить|побороться|зарубиться|fight(?:ing)?\b|attack\b|battle\b)"
)
_HUNT = re.compile(r"\b(?:фарм|охот|пойти на |идти на |hunt|farm)")
_BOT = re.compile(r"\b(?:ботом|бота|bot)\b")


def battle_topics(query: str, *, russian: bool) -> tuple[str, ...]:
    text = re.sub(r"[^а-яa-z0-9@]+", " ", query.lower().replace("ё", "е"))
    if _OTHER.search(text):
        return ()
    duel = _DUEL.search(text)
    pve = _PVE.search(text)
    mob = _MOB.search(text)
    if not (duel or pve or _ACTION.search(text) or (mob and _HUNT.search(text))):
        return ()

    player = bool(duel or _PLAYER.search(text))
    monster = bool(pve or mob or _BOT.search(text))
    options = ("дуэль", "бить моба") if russian else ("duel", "fight mob")
    if player == monster:
        return options
    return (options[0] if player else options[1],)

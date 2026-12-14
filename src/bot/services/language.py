from src.bot.dialogs import BASE_LANGUAGE, LineText
from src.bot.repositories import ChatRepository, UserRepository
from src.bot.services.dialog import DialogService


class LanguageService:
    def __init__(
        self,
        user_repository: UserRepository,
        chat_repository: ChatRepository,
        dialog_service: DialogService,
    ) -> None:
        self.user_repository = user_repository
        self.chat_repository = chat_repository
        self.dialog_service = dialog_service

    async def choose_for_user(self, telegram_id: int, language: str) -> None:
        await self.user_repository.change_data(telegram_id, language=language)

    async def choose_for_chat(self, chat_id: int, title: str | None, language: str) -> None:
        await self.chat_repository.set_language(chat_id, title, language)

    # Новый чат говорит на языке Telegram того, кто добавил бота.
    async def greet_chat(
        self, chat_id: int, title: str | None, telegram_code: str | None
    ) -> str:
        language = self.dialog_service.language_for(telegram_code)
        return await self.chat_repository.set_language(
            chat_id, title, language, keep_chosen=True
        )

    async def set_polite(self, chat_id: int, polite: bool) -> None:
        if chat_id > 0:
            await self.user_repository.change_data(chat_id, polite=polite)
        else:
            await self.chat_repository.set_polite(chat_id, polite)

    async def text_for(self, chat_id: int) -> LineText:
        return self.dialog_service.text_in(*await self.settings(chat_id))

    async def of_chat(self, chat_id: int) -> str:
        language, _ = await self.settings(chat_id)
        return language

    async def settings(self, chat_id: int) -> tuple[str, bool]:
        if chat_id > 0:
            row = await self.user_repository.reply_settings(chat_id)
            chosen, telegram, polite = row or (None, None, False)
            return chosen or self.dialog_service.language_for(telegram), polite
        language, polite = await self.chat_repository.reply_settings(chat_id)
        return language or BASE_LANGUAGE, polite


__all__ = ["LanguageService"]

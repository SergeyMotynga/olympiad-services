class AccessUnavailable(Exception):
    """Сервис доступа не вернул решение."""


class AccessDenied(Exception):
    """Операция недоступна пользователю."""


class TaskNotFound(Exception):
    """Задачи с переданным идентификатором нет."""


class TaskDeleted(Exception):
    """Задача удалена из каталога."""


class PrintSetNotFound(Exception):
    """Комплекта с переданным идентификатором нет."""


class InvalidPrintSelection(Exception):
    """Выбор администратора не подходит для печати комплекта."""


class PrintSetConflict(Exception):
    """Идентификатор выпуска уже использован для другого состава."""

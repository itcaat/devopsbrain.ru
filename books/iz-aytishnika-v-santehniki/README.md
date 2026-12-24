# Из айтишника в сантехники

Юмористическое руководство по миграции из цифрового мира в физический

Никита Рукавков

[Рисунок обложки](assets/cover/escape.png) · [Предисловие](manuscript/front/foreword.md) · [Журнал работы](editorial/progress.md)

[Интерактивная карта сюжета](editorial/story-map.html) · [PNG](editorial/story-map.png) · [SVG](editorial/story-map.svg)

## I. Кризис цифрового существования

[Заставка](assets/illustrations/part-1.png)

1. [Мне 40, я умею Kubernetes, но не умею поменять смеситель](manuscript/chapters/01-kubernetes-i-smesitel.md)
2. [Когда ты в последний раз видел результат своей работы?](manuscript/chapters/02-polka.md)
3. [Выгорание, дейлики и другие причины купить разводной ключ](manuscript/chapters/03-dezhurstvo.md)
4. [Искусственный интеллект и естественная протечка](manuscript/chapters/04-pomoshchnik.md)
5. [Сколько на самом деле зарабатывает сантехник](manuscript/chapters/05-zarabotok.md)

## II. Знакомство с новым стеком технологий

[Заставка](assets/illustrations/part-2.png)

6. [Hardware для начинающих](manuscript/chapters/06-hardware.md)
7. [Архитектура водоснабжения](manuscript/chapters/07-vodosnabzhenie.md)
8. [TCP/IP для жидкостей](manuscript/chapters/08-tcp-ip.md)
9. [Legacy-инфраструктура](manuscript/chapters/09-legacy.md)
10. [Dependency Management](manuscript/chapters/10-dependency-management.md)
11. [Монолит или микросервисы?](manuscript/chapters/11-razvodka.md)

## III. Первые изменения в продакшене

[Заставка](assets/illustrations/part-3.png)

12. [Hello, World! Меняем смеситель](manuscript/chapters/12-smesitel.md)
13. [Где именно держится вода](manuscript/chapters/13-uplotnenie.md)
14. [CRUD над трубами](manuscript/chapters/14-truby.md)
15. [Garbage Collection. В квартире пахнет канализацией](manuscript/chapters/15-sifon.md)
16. [Race Condition в душевой кабине](manuscript/chapters/16-dush.md)
17. [Тестирование под нагрузкой](manuscript/chapters/17-ispytanie.md)

## IV. Site Reliability Plumbing

[Заставка](assets/illustrations/part-4.png)

18. [Observability в ванной комнате](manuscript/chapters/18-datchik.md)
19. [High Availability. Оставьте мне кухню](manuscript/chapters/19-vetvi.md)
20. [Incident Management. Соседи снизу уже звонят](manuscript/chapters/20-zvonok.md)
21. [Rollback невозможен. Две дырки в плитке](manuscript/chapters/21-plitka.md)
22. [Postmortem без поиска виноватых](manuscript/chapters/22-razbor.md)
23. [Infrastructure as Code. Можно мне позвонить тому, кто это делал?](manuscript/chapters/23-peredacha.md)

## V. От инженера к ремесленнику

[Заставка](assets/illustrations/part-5.png)

24. [Первый платный заказ](manuscript/chapters/24-pervyi-zakaz.md)
25. [Самозанятость, ИП и прочие production-зависимости](manuscript/chapters/25-npd.md)
26. [Оценка задач без Story Points](manuscript/chapters/26-smeta.md)
27. [А можно заодно ещё вот это?](manuscript/chapters/27-zaodno.md)
28. [Масштабирование бизнеса](manuscript/chapters/28-brigada.md)
29. [Автоматизация сантехника](manuscript/chapters/29-avtomatizatsiya.md)

## VI. Жизнь после IT

[Заставка](assets/illustrations/part-6.png)

30. [Теперь у меня болит спина по другой причине](manuscript/chapters/30-spina.md)
31. [Почему я больше не боюсь понедельников](manuscript/chapters/31-ponedelnik.md)
32. [Стоит ли вообще уходить из IT?](manuscript/chapters/32-mesyats.md)
33. [Я всё-таки написал приложение для сантехников](manuscript/chapters/33-prilozhenie.md)

## Приложения

1. [Словарь с айтишного на сантехнический](manuscript/appendices/01-glossary.md)
2. [От новичка до самостоятельного мастера](manuscript/appendices/02-marshrut.md)
3. [Три комплекта инструментов с учебными бюджетами](manuscript/appendices/03-instrumenty.md)
4. [Что согласовать до отключения воды](manuscript/appendices/04-soglasovaniya.md)
5. [Как разобрать аварию, когда уже можно сесть](manuscript/appendices/05-postmortem.md)
6. [Двадцать упражнений, после которых соседи спят спокойно](manuscript/appendices/06-praktika.md)
7. [Собеседование на Senior Plumbing Engineer](manuscript/appendices/07-interview.md)

[Примечания и источники](manuscript/back/sources.md) · [Задняя обложка](manuscript/back/back-cover.md)

## Работа над рукописью

Карта содержит спойлеры. Откройте HTML в браузере локально. Нажмите номер главы, чтобы проследить её связи, или выберите героя. Карта хранится отдельно от рукописи. Для обновления отредактируйте [связи](editorial/story-map.yml) и запустите из корня репозитория `make book-map NAME=iz-aytishnika-v-santehniki`. Для экспорта PNG нужен `rsvg-convert`.

Порядок глав и частей задан в [book.yml](book.yml). В файлах Markdown меняйте текст и заголовки без нумерации. Вставляйте иллюстрации относительными ссылками. Название и подзаголовок уточнены автором после составления [исходного брифа](BOOK_BRIEF.md). Имя автора берётся из поля `author`. [Шаблон обложки](assets/cover/cover.typ) набирает название шрифтом DIN Condensed Bold.

Для проверки из корня сайта выполните `make book-check`. Для статистики выполните `make book-stats`. В этом каталоге можно запустить `python3 scripts/check.py` с установленным PyYAML. [Общая инструкция по окружению](../README.md).

[Карта сюжета](editorial/continuity.md) · [Иллюстрации](editorial/art-direction.md) · [Проверка фактов](editorial/sources.md)

Из корня сайта запустите `make pdf`. Команда проверит рукопись и запишет пробный макет в `dist/iz-aytishnika-v-santehniki.pdf`. После правок проверьте окончания глав. Для глав из списка `compact` в манифесте шаблон немного уменьшает межстрочный и межабзацный интервалы.

Команда `make selfpub NAME=iz-aytishnika-v-santehniki` собирает электронное издание в `dist/iz-aytishnika-v-santehniki/selfpub/` и архив рядом с ним. [Настройки карточки и страницы «Об авторе»](selfpub.yml) и [список проверок перед отправкой](editorial/selfpub-checklist.md) хранятся вне рукописи. Для проверки разворотов есть `make print`. Обе команды сохраняют авторский PDF без изменений.

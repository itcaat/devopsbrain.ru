# Что сохраняют Git и Agent Substrate

Эксперимент сравнивает два окружения на одном Worker. В `work` скрипт создаёт локальный Git-репозиторий, клонирует его, меняет целочисленное деление на обычное и отправляет коммит в ветку `review`. Затем он запускает Python под отладчиком и останавливается в функции `average`. Сеанс `fresh` клонирует ту же ветку из Git bundle. Обмен с внешними Git-сервисами и моделью не требуется.

## Подготовка

Понадобятся Bash, Docker, curl 7.76 или новее, jq, column и kubectl с плагином kubectl-ate. Для установки Substrate также нужен Go. На чистом стенде пройдите [Quickstart проверенной версии](https://github.com/agent-substrate/substrate/blob/2ca9b6e22e656fe6e4d0948f2298a6ab49bf42c3/docs/get-started/quickstart.md) до установки плагина включительно. Скрипт создания kind пересоздаёт одноимённый кластер. Лаборатория рассчитана на отдельный локальный стенд kind-kind с gVisor, реестром localhost:5001 и учебной учётной записью ate-client. Из демо counter берётся адрес образа Worker.

Убедитесь, что имена company-agents-lab и lab-code свободны. Из распакованного каталога выполните один раз следующие команды.

```bash
bash setup.sh
kubectl --context kind-kind get workerpool teams -n company-agents-lab
```

Дождитесь одной готовой реплики. Оставьте два прокси работать в отдельных терминалах.

```bash
# Первый терминал
kubectl ate --context kind-kind proxy actor work 18439:8080 -a lab-code
```

```bash
# Второй терминал
kubectl ate --context kind-kind proxy actor fresh 18440:8080 -a lab-code
```

## Проверка

В третьем терминале выполните команды по очереди, один раз каждую.

```bash
# Сверьте коммит в origin и аргументы в pdb.
bash lab.sh start
# У work должен появиться снимок MEMORY.
bash lab.sh pause
# У fresh будет тот же коммит и свободный ранее Worker.
bash lab.sh clone
# Поставьте fresh на паузу и продолжите работу в прежнем pdb.
bash lab.sh resume
```

В начале и в конце опыта должны совпасть все пять чисел. Последняя команда также выполняет `return` в отладчике. Файл `review.bundle` содержит Git-ветку, которую клиент передаёт в чистое окружение. Внутри Actor работает `actor.py`, а `status.sh` запрашивает состояние сеансов у API Substrate. Прочерк в столбце SAVED означает, что в статусе нет снимка с завершённой загрузкой.

## Очистка

Остановите оба прокси сочетанием Ctrl+C. Из каталога примера выполните `bash cleanup.sh`. Скрипт удаляет созданные для опыта Actor, шаблон, пространство lab-code и namespace company-agents-lab вместе с пулом. Локальный review.bundle можно удалить вместе с распакованным каталогом.

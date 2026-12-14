# SRE-агент для Slack

Учебное приложение разбирает один инцидент. Service checkout выбирает track=green, а у двух готовых Pod стоит track=blue. Модель сама выбирает, что проверить через MCP. Доступны пять инструментов чтения. Селектор исправляет человек.

## Запуск без Slack

Нужны Python 3.11+, Docker, kind, kubectl и локальный сервер модели с поддержкой tool calling через `/v1/chat/completions`. Используйте отдельный учебный кластер с контекстом kind-kind. Если его нет, создайте через `kind create cluster`. Не пересоздавайте существующий кластер. Для варианта с Substrate сначала прочитайте раздел про него ниже.

```bash
# Проверьте, что выбран именно kind-kind.
kubectl config current-context
# Установите зависимости в отдельное окружение и проверьте код.
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v

# Укажите имя модели и порт уже запущенного сервера на 127.0.0.1.
# На стенде использовалась Qwen3.8-27B-oQ4e-mtp в MLX LM.
export SRE_LLM_PORT=18423
export SRE_MODEL=default_model
# Для Ollama используйте 11434 и имя модели из ollama list.

# Печатаем в терминале вызовы и ответы MCP.
export SRE_TRACE=1

# Работайте в новом namespace. Если он занят, остановитесь.
kubectl create namespace sre-lab
kubectl apply -f checkout.yaml
kubectl rollout status deployment/checkout -n sre-lab

# Воспроизведите упоминание. Ожидается ноль готовых адресов.
python replay.py check

# Верните селектор на blue и дождитесь появления адресов.
kubectl patch service checkout -n sre-lab --type=merge \
  -p '{"spec":{"selector":{"track":"blue"}}}'
kubectl get endpointslice -n sre-lab -l kubernetes.io/service-name=checkout

# Второе событие от другого дежурного в том же треде. Ожидается 0 → 2.
python replay.py compare
```

Для произвольного вопроса выполните `python hub.py ask 'Какой targetPort у Service checkout?'`. Запросы через `ask` обращаются к отдельному сеансу inc-42. Не смешивайте `ask` с `replay` внутри одного разбора. Слова `check` и `compare` в `replay.py` выбирают тексты учебных событий Slack. Порядок проверок и формулировки ответа зависят от модели. Первый замер в local сохраняется в incidents.sqlite3. Для чистого повтора сохраните файл под новым именем и верните исходный Service командой `kubectl apply -f checkout.yaml`.

## Подключение Slack

Создайте тестовое Slack-приложение из slack.yaml, установите его в workspace и пригласите в тестовый канал. Передайте через окружение SLACK_BOT_TOKEN (xoxb), SLACK_APP_TOKEN (xapp с connections:write), SLACK_TEAM_ID, SLACK_CHANNEL_ID и SLACK_USERS (ID пользователей через запятую без пробелов). Не сохраняйте токены в репозитории и образе. Все участники канала увидят ответ.

Запустите `python hub.py slack`. В новом треде отправьте **@sre Клиент получает Connection refused от checkout. В чём причина?** После исправления ответьте в том же треде **@sre Сравни с первым замером. Что изменилось у checkout? Проверь свежие данные.** В каждом сообщении нужно упоминание.

## Agent Substrate

Для этой версии нужен kind с gVisor, локальным реестром localhost:5001, плагином kubectl-ate и установленным [демо counter](https://github.com/agent-substrate/substrate/blob/2ca9b6e22e656fe6e4d0948f2298a6ab49bf42c3/demos/counter/README.md). Пул counter нужен как источник адреса образа Worker. Для эксперимента используется отдельный пул. Полная инструкция приведена в статье.

```bash
# Из каталога примера собираем локальный образ Actor.
tag=localhost:5001/sre-agent:ai
docker build -t "$tag" .
docker push "$tag"
image=$(docker image inspect "$tag" --format '{{index .RepoDigests 0}}')
worker=$(kubectl get workerpool counter -n ate-demo-counter -o jsonpath='{.spec.workerImage}')

# В уже созданном namespace sre-lab запускаем Worker и регистрируем шаблон.
sed "s|WORKER_IMAGE|$worker|" pool.yaml | kubectl create -f -
kubectl ate create atespace sre-lab
sed "s|AGENT_IMAGE|$image|" template.yaml | kubectl ate create actor-template -f -
# Дождитесь GOLDEN TAG.
kubectl ate get actor-template sre -a sre-lab

# Запускайте одну копию AgentHub. Прокси занимает 127.0.0.1:18081 на время проверки.
export SRE_BACKEND=substrate
```

Теперь повторите разбор с исходным селектором green. Начальные данные в Actor независимы от SQLite. При повторном запуске на том же инциденте они сохраняются до удаления Actor.

## Ограничения

Инструменты tools_k8s.py запускают kubectl с --as от имени sre-reader. Локальной учётной записи требуется право impersonation. У процесса на ноутбуке остаётся доступ к kubeconfig. Это локальный стенд. Не запускайте его с боевыми данными. Один процесс сериализует вызовы, список event_id живёт в памяти. Смена процесса может привести к повторной публикации. В учебной диагностике предполагаются только метки app и track у селектора и один стек IP.

## Уборка

Остановите приложение. Если использовали Substrate, найдите созданные вами сеансы через `kubectl ate get actors -a sre-lab`, удалите каждый через `kubectl ate delete actor ИМЯ -a sre-lab`, затем выполните `kubectl ate delete actor-template sre -a sre-lab` и `kubectl ate delete atespace sre-lab`. Удалите только созданное для опыта пространство Kubernetes через `kubectl delete namespace sre-lab`. База SQLite остаётся в каталоге запуска.

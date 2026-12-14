---
title: "Как Agent Substrate сохраняет состояние SRE-агента между сообщениями в Slack"
date: 2026-12-12T15:00:00+03:00
aliases:
  - /posts/2026-12-12-agent-substrate/
description: "На примере сбоя в Kubernetes разбираем, как модель выбирает проверки через MCP и что стоит сохранить между сообщениями в Slack. Проверяем восстановление памяти в Agent Substrate."
tags: [kubernetes, sre, devops, ai]
thumbnail: "images/agent-substrate-preview.png"
thumbnail_native_ratio: true
toc: true
tldr: "Модель находит причину Connection refused. Дежурный исправляет селектор Service и просит сравнить результат с первым замером. Разберём, когда для этого достаточно SQLite и как Agent Substrate восстанавливает состояние процесса на другом Worker."
---

После переключения трафика на новую версию **checkout** клиент получает `Connection refused`. Дежурный открывает Slack и упоминает в канале SRE-агента.

> **@sre** Клиент получает Connection refused от checkout. В чём причина?

В сообщении нет ни слова о том, что именно проверять. Возможно, у приложения не осталось работающих реплик. А может, с ними всё в порядке, но Kubernetes не направляет к ним запросы.

Давайте посмотрим, как агент разобрался с этим на локальном стенде. А потом поменяем Pod, в котором он работал, и попросим в том же треде сравнить состояние сервиса до и после исправления.

## Как агент выбирает, что проверить

Назовём приложение, которое принимает упоминания из Slack, **AgentHub**. Оно проверяет, кто задал вопрос, и передаёт модели текст сообщения вместе с описаниями доступных инструментов. На стенде их пять. Через них можно узнать, куда Service направляет запросы, какие порты использует и по каким меткам выбирает Pod. Ещё два инструмента позволяют проверить состояние самих Pod и число реплик Deployment.

![AgentHub передаёт вопрос модели. Та выбирает инструмент, AgentHub запрашивает данные через MCP и возвращает их модели. Замеры хранятся в SQLite.](images/sre-slack.png)

Модель может ответить текстом или запросить вызов инструмента. Такой механизм называется [tool calling](https://docs.ollama.com/capabilities/tool-calling). В нашем случае первым пришёл запрос на вызов `ready_endpoints`. Этот инструмент смотрит в [EndpointSlice](https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/), куда Kubernetes записывает адреса для Service.

Для связи с инструментами используем [Model Context Protocol (MCP)](https://modelcontextprotocol.io/specification/latest/server/tools). По этому протоколу AgentHub получает у MCP-сервера список доступных функций и их описания. Когда модель выбрала функцию, AgentHub проверяет имя и аргументы, просит сервер выполнить её и возвращает результат модели. Вот ответ на первый запрос.

```json
{"ready_addresses": 0, "ports": []}
```

У **checkout** нет ни одного готового адреса. Пока обе версии подходят. Чтобы их различить, модель запросила `pod_health`. В ответе оказались два готовых Pod с метками `app=checkout` и `track=blue`.

Оба Pod готовы, так почему же Service их не видит? Следующим модель выбрала `service_selector`.

```json
{"app": "checkout", "track": "green"}
```

Теперь данных хватило для ответа. Service выбирает Pod сразу по двум меткам. Значение `app` совпадает, а вот трафик уже переключили на **green**, хотя в кластере работают только реплики **blue**.

![Оба Pod с меткой track=blue готовы. Пока Service выбирает green, в EndpointSlice нет адресов. После возврата на blue появляются два адреса.](images/sre-selector.png)

Эту последовательность легко принять за заранее написанный сценарий. Поэтому я задал той же модели более узкий вопрос. Ниже оба запроса и порядок вызовов из терминала. Для первого оставил только строку с инструментами.

```bash
# Передаём модели только симптом, без списка проверок.
python hub.py ask 'Клиент получает Connection refused от checkout. В чём причина?'

# Теперь уточняем один параметр Service.
python hub.py ask 'Какой targetPort у Service checkout?'
```

```text
MCP: ready_endpoints → pod_health → service_selector

У Service checkout один порт: port 80, targetPort 80.
MCP: service_ports
```

Во втором случае модель сразу запросила порты и закончила проверку. **В коде задано, что агенту разрешено делать. Какой инструмент вызвать следующим и когда остановиться, решает модель.** При другом запуске порядок может отличаться. На один вопрос даём до пяти вызовов, каждый инструмент доступен один раз. Менять объекты Kubernetes через них нельзя.

## Что сохранить до следующего сообщения

На стенде дежурный знает, что трафик пока должна принимать версия **blue**, и возвращает селектор на неё. В том же треде появляется ещё одно упоминание.

> **@sre** Сравни с первым замером. Что изменилось у checkout? Проверь свежие данные.

Если сейчас опросить Kubernetes, мы увидим два готовых адреса и `track=blue` у Service. Из этих данных уже не узнать, что при первом запросе адресов было ноль, а селектор указывал на **green**.

Поэтому сохраним сами ответы инструментов. В качестве ключа возьмём ID рабочего пространства Slack, канал и [временную метку первого сообщения](https://docs.slack.dev/messaging/retrieving-messages/) в треде. Даже если дежурный сменится, следующий инженер с доступом к агенту сможет продолжить разбор.

В простейшем варианте AgentHub записывает первый и последний замеры в **SQLite**. При следующем упоминании передаёт их модели вместе с новым вопросом. Модель может запросить свежие данные и сравнить их с исходными. Вот что изменилось на стенде.

| Что проверили | При сбое | После исправления |
| --- | --- | --- |
| Селектор Service | `track=green` | `track=blue` |
| Готовые Pod | 2 с `track=blue` | 2 с `track=blue` |
| Готовые адреса | 0 | 2 |

Обратите внимание, сами Pod менять не пришлось. Осталось проверить, проходит ли HTTP-запрос со стороны клиента. Это сделаем отдельно, у модели доступа к клиенту нет.

## Когда пригодится Agent Substrate {#agent-substrate}

Для этой проверки я бы оставил **SQLite**. Первый замер занимает несколько строк, а свежие данные о кластере каждый раз всё равно придётся запрашивать заново.

Теперь представьте, что у **checkout** пропадала только часть запросов и после переключения трафика нужно выяснить, какие именно. Агент уже разобрал архив логов, построил в памяти индекс по `request_id` и связал неудачные попытки с конкретными Pod. Через час в тред приходит ещё один ID. Если процесс остановили, индекс придётся построить заново или заранее предусмотреть его сохранение.

Можно оставлять по Pod на каждый разбор. Пока дежурный проверяет гипотезу, процесс будет занимать память, а Kubernetes продолжит учитывать [запрошенные ресурсы](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/). [Agent Substrate](https://github.com/agent-substrate/substrate) даёт ещё один вариант — снять состояние процесса, освободить место для другого разбора и возобновить работу по следующему сообщению.

На стенде проверим сам механизм. В памяти процесса оставим ответы инструментов и случайную метку сеанса. Между двумя сообщениями заменим Pod. Если агент запустится с нуля, у него не будет ни первого замера, ни прежней метки.

### Кто находит нужного агента

В Substrate экземпляр приложения называется **Actor**. Создадим по Actor на каждый тред. Для имени возьмём хеш того же ключа, по которому искали замеры в SQLite. Программу, которую надо запустить, её образ и лимиты CPU и памяти опишем в **ActorTemplate**.

![AgentHub связывает тред с именем Actor. Через локальный прокси запрос доходит до atenet-router. Маршрутизатор вызывает ResumeActor и дожидается запуска приложения на Worker.](images/sre-router.png)

**AgentHub** проверяет доступ и находит Actor в пространстве имён Substrate (Atespace) **sre-lab**. Если это первая проверка, создаёт его из шаблона. Для связи с Actor на время задания открывает локальный прокси `kubectl ate proxy`.

**atenet-router** получает запрос для конкретного Actor. Если тот на паузе, маршрутизатор [вызывает ResumeActor](https://github.com/agent-substrate/substrate/blob/main/docs/concepts/architecture.md) и ждёт готовности приложения. Kubernetes уже запустил Pod из пула **WorkerPool**. Этот Pod зарегистрирован в Substrate как **Worker**. Планировщик Substrate выбирает Worker для Actor, а агент продолжает с сохранённого состояния, если удалось восстановить память.

Внутри Actor работает небольшой процесс Python. Он хранит замеры и собирает очередной запрос к модели. AgentHub передаёт его локальному серверу модели и возвращает ответ в Actor. Если модель выбрала инструмент, AgentHub вызывает его через MCP и передаёт результат обратно. Сама модель, токены Slack и kubeconfig остаются за пределами Actor.

Когда получен ответ, AgentHub закрывает прокси и сам вызывает `kubectl ate suspend actor` с флагом `--mode=sync`. В этом примере он ждёт записи снимка в хранилище и только после этого публикует результат в треде.

{{< spoiler "Как оценить ёмкость пула" >}}

Возьмём для расчёта 1 000 открытых разборов, из которых одновременно активны 50. Если для каждого держать отдельный Pod с запросом 2 GiB памяти, планировщик Kubernetes учтёт 2 000 GiB. Для 50 активных разборов при тех же 2 GiB и одном CPU на каждый потребуется 100 GiB и 50 CPU. Добавим 25% запаса и округлим вверх до 63 мест.

| Что доступно одному Worker | Сколько Actor поместится |
| --- | ---: |
| 20 мест для Actor | 20 |
| 32 GiB памяти | 16 |
| 8 CPU | 8 |

Первым закончится CPU. Для 63 мест понадобится восемь таких Workers. Это условный расчёт. На практике нужно ещё учесть накладные расходы изоляции и одновременное восстановление нескольких снимков. Вариант с общей базой и короткими заданиями тоже позволяет обслуживать много тредов небольшим числом Pods.

{{< /spoiler >}}

## Проверяем восстановление на другом Worker

Я проверил этот сценарий на однонодовом kind с Kubernetes 1.37.0 на ARM64. В роли **checkout** выступает nginx. Для эксперимента хватит двух запросов из терминала. Они попадут в один и тот же Actor **inc-42**, как два сообщения из одного треда. Slack подключать не потребуется.

[Скачать учебный пример и манифесты](slack-sre.zip). В README есть вариант с SQLite и описание того, как воспроизвести события Slack. На стенде я передавал обработчику тестовые события локально. В настоящий Slack сообщения не отправлял.

Для повторения опыта понадобятся Docker, kind, `kubectl`, `jq`, Python 3.11 или новее и локальный сервер модели с поддержкой вызова инструментов. Пример рассчитан на контекст **kind-kind** с установленным Substrate.

{{< spoiler "Как подготовить kind с Agent Substrate" >}}

Для установки нужны Go, Git и локальный реестр образов. На моём стенде Substrate уже был установлен. Для нового стенда используйте [инструкцию проекта](https://github.com/agent-substrate/substrate/blob/2ca9b6e22e656fe6e4d0948f2298a6ab49bf42c3/docs/guides/operator-install.md). Ниже команды для той же версии с gVisor.

**Скрипт установки пересоздаёт кластер с именем kind.** Проверьте `kind get clusters` и пропустите установку, если такой кластер уже есть и вы хотите его сохранить.

```bash
# Скачиваем исходники и переходим в каталог со скриптами установки.
git clone https://github.com/agent-substrate/substrate.git
cd substrate

# Берём версию, на которой запускался агент.
git checkout --detach 2ca9b6e22e656fe6e4d0948f2298a6ab49bf42c3

# Скрипт пересоздаёт кластер kind в Docker. По умолчанию он удалит
# существующий кластер с именем kind, если такой уже есть.
hack/create-kind-cluster.sh

# Включаем профиль kind для установщика Substrate.
export ATE_INSTALL_KIND=true

# Устанавливаем Substrate с gVisor и провайдером учётных данных Kubernetes.
# Разрешаем клиенту atenet-client подключаться к маршрутизатору.
go run ./cmd/ate-setup deploy ate-system \
  --sandbox-classes=gvisor \
  --credential-provider='{"name":"k8s.io"}' \
  --ingress-allowed-spiffe-ids=spiffe://cluster.local/ns/ate-system/sa/atenet-client

# Устанавливаем плагин, через который kubectl обращается к API Substrate.
go install ./cmd/kubectl-ate

# Добавляем стандартный каталог утилит Go в PATH, чтобы kubectl нашёл плагин.
export PATH="$(go env GOPATH)/bin:$PATH"
```

Проверим, что API-сервер Substrate готов принимать запросы.

```bash
# Ждём готовности реплик ate-api-server.
kubectl rollout status deployment/ate-api-server -n ate-system
```

```text
deployment "ate-api-server" successfully rolled out
```

Для сборки Worker с gVisor воспользуемся [демо со счётчиком](https://github.com/agent-substrate/substrate/blob/2ca9b6e22e656fe6e4d0948f2298a6ab49bf42c3/demos/counter/README.md). На моём стенде оно уже было развёрнуто. Дальше возьмём у пула `counter` только адрес готового образа Worker.

```bash
# Из каталога substrate готовим образ Worker в локальном реестре.
go run ./cmd/ate-setup deploy demo counter

# Проверяем, что у counter появились готовые реплики.
kubectl get workerpool counter -n ate-demo-counter
```

{{< /spoiler >}}

### Разворачиваем checkout

Распакуйте [архив](slack-sre.zip) и перейдите в каталог `slack-sre`. Все команды дальше выполняем оттуда.

```bash
# Проверяем выбранный кластер. Здесь ожидаем kind-kind.
kubectl config current-context

# Создаём окружение для Slack Bolt и Python SDK для MCP.
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

# Создаём отдельное пространство имён для эксперимента.
kubectl create namespace sre-lab

# Устанавливаем Deployment, Service и права на чтение.
kubectl apply -f checkout.yaml

# Дожидаемся, пока обе реплики пройдут проверку готовности.
kubectl rollout status deployment/checkout -n sre-lab
```

```text
deployment "checkout" successfully rolled out
```

У Service в манифесте намеренно указана другая версия. Воспроизведём ошибку со стороны клиента.

```bash
# Временный Pod проверяет доступность checkout по имени внутри кластера.
kubectl run probe -n sre-lab --rm -i --restart=Never \
  --image=nginx:1.28-alpine --command -- wget -q -T 5 -O /dev/null http://checkout/
```

В моём случае `wget` завершился с ошибкой. IP сервиса в вашем кластере будет своим.

```text
wget: can't connect to remote host (10.96.65.183): Connection refused
```

MCP-сервер запускает `kubectl` с флагом `--as`. Так в локальном kind можно проверить права ServiceAccount **sre-reader**, если вам разрешено выполнять запросы от её имени (impersonation). У самого процесса на ноутбуке остаётся доступ к вашему kubeconfig. При переносе в кластер я бы запускал MCP-сервер отдельно с собственной ServiceAccount и без административного kubeconfig.

```bash
# Проверяем, может ли sre-reader посмотреть Pod.
kubectl auth can-i list pods -n sre-lab --as=system:serviceaccount:sre-lab:sre-reader

# Убеждаемся, что прав на исправление Service у этой роли нет.
kubectl auth can-i patch services -n sre-lab --as=system:serviceaccount:sre-lab:sre-reader
```

```text
yes
no
```

### Подключаем модель

Для опыта я запустил локальную Qwen3.8-27B-oQ4e-mtp через [MLX LM](https://github.com/ml-explore/mlx-lm/blob/main/mlx_lm/server.py). AgentHub обращается к `/v1/chat/completions` на `127.0.0.1`. Подойдёт и [Ollama с совместимым API](https://docs.ollama.com/api/openai-compatibility), если установленная модель поддерживает вызов инструментов.

```bash
# Для MLX LM указываем порт стенда и модель, с которой запустили сервер.
export SRE_LLM_PORT=18423
export SRE_MODEL=default_model

# Включаем вывод имён инструментов и ответов MCP в терминал.
export SRE_TRACE=1
```

Для Ollama замените порт на `11434` и укажите в `SRE_MODEL` имя своей модели из `ollama list`. Если модель не запросила ни одного инструмента, в ответе появится предупреждение об отсутствии свежих данных.

### Собираем свой образ и создаём пул

В архиве есть Dockerfile для `agent.py`, шаблон приложения и манифест WorkerPool. На стенде реестр `localhost:5001` доступен и Docker, и ноде kind.

```bash
# Собираем образ и отправляем его в локальный реестр.
tag=localhost:5001/sre-agent:ai
docker build -t "$tag" .
docker push "$tag"

# Получаем точный адрес опубликованного образа вместе с digest.
image=$(docker image inspect "$tag" --format '{{index .RepoDigests 0}}')

# Берём образ Worker с поддержкой gVisor из установленного демо.
worker=$(kubectl get workerpool counter -n ate-demo-counter -o jsonpath='{.spec.workerImage}')

# Создаём отдельный пул и пространство имён Substrate для нашего агента.
sed "s|WORKER_IMAGE|$worker|" pool.yaml | kubectl create -f -
kubectl ate create atespace sre-lab

# Подставляем адрес агента в шаблон и проверяем готовность.
sed "s|AGENT_IMAGE|$image|" template.yaml | kubectl ate create actor-template -f -
kubectl ate get actor-template sre -a sre-lab
```

Дождитесь, пока в столбце **GOLDEN TAG** появится значение. Оно означает, что Substrate подготовил начальный снимок приложения. В нём ещё нет данных об инциденте.

```text
ATESPACE   NAME   GOLDEN TAG                             ERROR   AGE
sre-lab    sre    aeeb03fc-0846-43f8-b0fd-04d7b441e365           5m32s
```

{{< spoiler "Как посмотреть YAML пула и шаблона" >}}

```bash
# WorkerPool — объект Kubernetes. Для него используем namespace.
kubectl get workerpool sre -n sre-lab -o yaml

# ActorTemplate хранится в Substrate. Для него указываем Atespace.
kubectl ate get actor-template sre -a sre-lab -o yaml
```

В манифесте пула найдите метку `workload: sre`. В шаблоне она входит в `workerSelector`. Так Substrate отличает наш пул от пула счётчика. Агент получает половину CPU и 256 MiB памяти. Вот нужная часть вывода.

```yaml
resources:
  limits:
    cpuMillicores: "500"
    memoryBytes: "268435456"
snapshotConfig:
  goldenSnapshotConfig:
    mode: GOLDEN_SNAPSHOT_MODE_ENABLED
  preferredFidelity: SNAPSHOT_FIDELITY_MEMORY
workerSelector:
  matchLabels:
    workload: sre
```

{{< /spoiler >}}

### Записываем первый замер в память

В режиме **substrate** AgentHub не обращается к SQLite. Если вы уже успели поправить селектор, перед первым запросом верните в учебном Service `track=green`.

```bash
# Воспроизводим тот же сбой только в учебном Service.
kubectl patch service checkout -n sre-lab --type=merge \
  -p '{"spec":{"selector":{"track":"green"}}}'

# Переключаем AgentHub на Substrate и проверяем метки Pod.
export SRE_BACKEND=substrate
kubectl get pod -n sre-lab -l app=checkout -L track

# Сохраняем вывод терминала, чтобы потом сравнить метки сеанса.
python hub.py ask 'Клиент получает Connection refused от checkout. В чём причина?' 2>&1 | tee before.log

# Оставляем на экране только порядок вызовов и метку.
grep -E '^MCP:|^Метка' before.log

# Проверяем, сохранилась ли память после ответа.
kubectl ate get actor inc-42 -a sre-lab -o json |
  jq '.status | {state, fidelity:.snapshots[0].fidelity}'
```

![Агент выбрал три проверки. Метка сеанса fe6fc35cbffa, Actor на паузе, в статусе подтверждён снимок памяти.](images/sre-check.png)

Метка **fe6fc35cbffa** появилась при первом замере. Её сгенерировал код внутри Actor. В следующем запросе передавать её не будем.

В шаблоне указано, какой снимок мы хотим получить. В статусе Actor видно, что в итоге сохранилось. В нашем случае это **SNAPSHOT_FIDELITY_MEMORY**. Файловые уровни `VOLUMES` и `ROOTFS` не сохраняют переменные Python.

### Меняем Worker и повторяем проверку

Перед заменой убедимся, что снимок записан и Worker свободен. На стенде в столбце **ACTORS** было `0/1000`. Если в пуле остались активные задания, не удаляйте Pod.

```bash
# Проверяем, что снимок inc-42 перешёл в SNAPSHOT_STORAGE_STATE_COMPLETED.
kubectl ate get actors -a sre-lab -o json |
  jq -r '.actors[] | [.metadata.name, .status.snapshots[0].durableSnapshot.state] | @tsv'

# Смотрим загрузку и имя Worker в нашем учебном пуле.
kubectl ate get workers | grep sre-lab
```

В моём случае свободный Worker назывался `sre-867989d75c-z6bp8`. Для своего стенда подставьте имя из вывода выше без префикса `sre-lab/`.

```bash
# Удаляем свободный Worker Pod. Deployment создаст ему замену.
kubectl delete pod -n sre-lab sre-867989d75c-z6bp8
kubectl rollout status -n sre-lab deployment/sre --timeout=90s

# Возвращаем Service на версию blue.
kubectl patch service checkout -n sre-lab --type=merge \
  -p '{"spec":{"selector":{"track":"blue"}}}'

# Проверяем, что в EndpointSlice появились оба адреса.
kubectl get endpointslice -n sre-lab -l kubernetes.io/service-name=checkout

# Передаём только новый вопрос. Первый замер остался в памяти Actor.
python hub.py ask 'Сравни с первым замером. Что изменилось у checkout? Проверь свежие данные.' 2>&1 | tee after.log

# Сверяем метку и последовательность вызовов с первым запуском.
grep -E '^MCP:|^Метка' after.log
```

![После смены Worker метка сеанса осталась прежней. Модель сравнила селекторы и число готовых адресов.](images/sre-compare.png)

Новый процесс AgentHub получил ответ с прежней меткой **fe6fc35cbffa**. В текущем состоянии **checkout** уже нет `track=green`. Старое значение модель получила из восстановленного Actor, а два готовых адреса увидела в свежем ответе MCP.

Напоследок сверим события Kubernetes, источник снимка в логах `atelet` и результат запроса к приложению.

```bash
# Смотрим имена старого и нового Worker Pod.
kubectl get events -n sre-lab | awk '/SuccessfulCreate.*sre-/ {print $NF}'

# На однонодовом стенде берём последнее восстановление inc-42 за 15 минут.
kubectl logs -n ate-system ds/atelet -c atelet --since=15m |
  jq -Rc 'fromjson? | select(."ate.atespace" == "sre-lab" and
    ."ate.actor.name" == "inc-42" and .msg == "Restore timing breakdown") |
    [."ate.snapshot.fidelity", ."ate.snapshot.kind"]' | tail -1

# Ещё раз проверяем HTTP со стороны клиента.
kubectl run probe -n sre-lab --rm -i --restart=Never \
  --image=nginx:1.28-alpine --command -- wget -q -T 5 -O /dev/null http://checkout/ && echo 'HTTP OK'
```

![В терминале видны два разных Worker Pod, восстановление памяти из локального снимка и HTTP OK от тестового клиента.](images/sre-proof.png)

Worker сменился с **z6bp8** на **d4kq8**. Значение `memory` в логах подтверждает восстановление памяти, а `local` показывает, откуда взят снимок. Оба Pod работали на одной ноде. Перенос на другую ноду этот эксперимент не проверяет.

### Что произойдёт при потере ноды

[По умолчанию](https://github.com/agent-substrate/substrate/blob/main/docs/concepts/architecture.md) Substrate может подтвердить паузу после записи снимка на локальный диск и продолжить загрузку в объектное хранилище в фоне. Если нода вместе с диском пропадёт в этот момент, другой Worker может не получить последний замер.

Поэтому в примере AgentHub ждёт завершения загрузки с помощью `--mode=sync`. Для восстановления на другой ноде ещё нужны доступное хранилище и совместимая среда выполнения. На ноутбуке и кластер, и хранилище находятся на одной машине.

### Убираем за собой

Перед удалением проверьте, что в Atespace остался только учебный Actor **inc-42**. Файлы с выводом команд останутся в каталоге запуска.

```bash
# Проверяем список перед удалением. Удаляем только свой сеанс.
kubectl ate get actors -a sre-lab
kubectl ate delete actor inc-42 -a sre-lab

# Удаляем шаблон и ставшее пустым пространство Substrate.
kubectl ate delete actor-template sre -a sre-lab
kubectl ate delete atespace sre-lab

# Удаляем созданный для эксперимента namespace Kubernetes вместе с checkout.
kubectl delete namespace sre-lab
```

Пул `counter` на моём стенде существовал до эксперимента, поэтому я его оставил. Если вы ставили его только ради этой статьи, из каталога `substrate` с `ATE_INSTALL_KIND=true` выполните `go run ./cmd/ate-setup delete demo counter`.

## Какой вариант выбрать

Для **checkout** достаточно сохранить результаты вызовов MCP в базе и передать их модели при следующем упоминании. Это работает, даже если второе сообщение попадёт на другую реплику AgentHub с доступом к той же базе.

Снимок памяти я бы проверял там, где подготовка к следующему запросу занимает заметное время. Например, на том же индексе по `request_id` можно сравнить, что быстрее — построить его заново или восстановить процесс из снимка. При этом стоит учесть, сколько места займут снимки и сколько ресурсов потребуется для пула.

Один из примеров готовой платформы поверх Substrate — [Agent Executor от Google](https://cloud.google.com/blog/products/ai-machine-learning/agent-executor-googles-distributed-agent-runtime). В [описании стандартного runner](https://github.com/google/ax/blob/main/docs/runner.md) разобран вариант, где после паузы новый контейнер получает прежний каталог `/workspace`. Для нашего агента это важная деталь. Файл с первым замером в таком каталоге можно прочитать снова. Если индекс остался только в памяти Python, одного каталога для продолжения работы не хватит.

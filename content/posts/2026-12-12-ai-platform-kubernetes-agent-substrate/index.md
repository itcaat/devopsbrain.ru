---
title: "Строим AI-платформу нового поколения на базе Kubernetes и Agent Substrate"
date: 2026-12-12T15:00:00+03:00
aliases:
  - /posts/2026-12-12-agent-substrate/
description: "Как устроена инфраструктура для stateful-агентов поверх Kubernetes: WorkerPool, Actor, изоляция, checkpoint/restore и локальный запуск в kind."
tags: [kubernetes, ai, devops]
thumbnail: "images/agent-substrate-preview.png"
thumbnail_native_ratio: true
toc: true
tldr: "Агент может за пару минут подготовить правку, а потом полдня ждать вашего ответа. Разберёмся, как на это время освободить ресурсы в Kubernetes и с помощью Agent Substrate продолжить работу с того же места. На локальном стенде проверим, что происходит с файлами и памятью процесса после паузы."
---

Представьте, что вы строите внутреннюю AI-платформу для разработчиков. Одной из первых функций будет агент, которому прямо из GitLab можно поручить разобраться, почему упал пайплайн.

В десять утра вы отдаёте агенту задачу и уходите на созвон. Через пару минут агент уже успел склонировать репозиторий, воспроизвести падение теста и поправить код. Он присылает вам diff и спрашивает, можно ли создать merge request.

«Да, только добавь ещё тест на пустой ответ API», — отвечаете вы после обеда.

А что всё это время происходило с Pod, в котором работал агент?

## Представим платформу с тысячей ботов

Проще всего оставить Pod запущенным. Когда вы ответите, у агента под рукой и рабочая копия репозитория с его правками, и результаты предыдущего запуска тестов в памяти процесса.

Теперь представьте, что из тысячи таких агентов одновременно работают только 50. Остальные 950 ждут ответа. Даже если они почти не потребляют CPU, при размещении новых Pods планировщик Kubernetes по-прежнему учитывает ресурсы, которые мы запросили для каждого из них в `resources.requests`.

Можно удалить Pod на время ожидания. Если рабочая копия лежит на постоянном томе, файлы с правками сохранятся. А вот результаты тестов, которые агент держал только в памяти, потеряются. Придётся либо прогнать тесты заново, либо заранее научить агента сохранять результаты и загружать их при старте. И так для каждого приложения со своим набором данных.

Можно ли один раз решить эту задачу на уровне платформы? Похожий вопрос в июле 2026 года подняла Lin Sun в [блоге CNCF](https://www.cncf.io/blog/2026/07/14/is-a-pod-the-right-deployment-unit-for-an-ai-agent/) — обязательно ли привязывать жизненный цикл агента к жизненному циклу Pod?

Давайте посмотрим, как это устроено в Agent Substrate. Kubernetes запускает пул заранее подготовленных Pods. Каждый такой Pod в Substrate представлен как Worker. А сам экземпляр агента, к которому вы вернётесь после обеда, называется Actor.

![Слева за каждым из трёх ботов закреплён Pod. Справа на Worker работает только Actor 1, а состояние двух приостановленных Actors хранится в снимках.](images/actor-placement.png)

*Из трёх ботов работает один. Двое других ждут ответа разработчика.*

Когда агент попросит подтвердить создание merge request, наша платформа может приостановить Actor. Substrate сохранит снимок его состояния и освободит место на Worker для другой задачи. Когда вы ответите, платформе достаточно обратиться к тому же Actor. Восстановить его можно и на другом Worker.

Agent Substrate берёт на себя запуск и изоляцию приложений, сохранение и восстановление их состояния. Выбор LLM, промпты, инструменты и логика работы с GitLab остаются за разработчиками агента. Дальше разберёмся, что именно попадает в снимок, и проверим на локальном кластере, при каких условиях после паузы сохраняются даже значения переменных в памяти процесса.

## Модель ресурсов

Начнём с привычных аналогий. Важно, что соответствия не взаимозаменяемы: Node и Worker, например, относятся к разным уровням планирования.

| Kubernetes | Agent Substrate | Определение и назначение |
| --- | --- | --- |
| NodePool | WorkerPool | CRD: декларация пула прогретых Worker Pods, их ёмкости и параметров размещения. |
| Node | Worker | Запись об одном Worker Pod; может размещать несколько изолированных Actors в пределах ёмкости. |
| Pod template | ActorTemplate | Неизменяемое описание версии приложения: OCI-образ(ы), ресурсы и настройки snapshots. |
| Pod | Actor | Экземпляр шаблона с именем, состоянием и ссылками на snapshots. Может менять Worker. |
| kube-scheduler | Actor Scheduler | Выбирает Worker для активации Actor; Kubernetes scheduler выбирает Node для Worker Pod. |
| kubelet | atelet | Надзор за Actor на ноде: OCI bundles, запуск, checkpoint/restore и перенос snapshots. |
| Namespace | Atespace | Логическое пространство имён и граница авторизации ресурсов Actor; не Kubernetes Namespace. |
| kubectl | `kubectl ate` | CLI-плагин для обращения к собственному API Substrate. |

NodePool — распространённая абстракция управления группами нод, но не универсальный встроенный объект Kubernetes. Аналогии приведены для понимания, а не для точного сопоставления API.

### Actor — это не обязательно ИИ-агент

Actor может быть Python-ботом, HTTP-приложением, MCP-сервером или окружением coding-агента. Один ActorTemplate может породить множество Actors. Например, шаблон `coding-agent-v1` создаёт отдельные рабочие окружения для разных пользователей. Разные шаблоны, если совместимы с пулом, могут использовать общие Workers.

### Два API — два источника состояния

WorkerPool и SandboxConfig — CRD Kubernetes, их желаемое состояние хранится в etcd. ActorTemplate, Actor, Worker, Atespace и назначения Actors управляются API Substrate и хранятся в его PostgreSQL. Поэтому `kubectl get workerpools` работает, а для списка Actors нужен `kubectl ate get actors`. Благодаря такому [разделению API](https://github.com/agent-substrate/substrate/blob/main/docs/concepts/architecture.md) при каждой смене состояния Actor не приходится обращаться к kube-apiserver.

## Как всё связано внутри

В архитектуре работают два независимых контура управления. Первый занимается инфраструктурой, второй — быстрым распределением логических приложений по готовым средам исполнения.

![Kubernetes размещает Worker Pod на ноде. Планировщик Substrate выбирает Worker для Actor, а atelet управляет запуском и восстановлением через ateworker.](images/substrate-control-planes.png)

*На одной ноде kubelet запускает Worker Pod, а atelet управляет двумя изолированными Actors внутри него.*

### Контур Kubernetes: подготовка ресурсов

Администратор создаёт WorkerPool. atecontroller наблюдает CRD и согласует Deployment с нужным количеством Worker Pods. Стандартные контроллеры Kubernetes создают Pods, kube-scheduler назначает их на Node, kubelet запускает контейнеры. SandboxConfig определяет набор runtime-артефактов и версий для выбранного sandbox-класса.

### Контур Substrate: управление экземплярами

ate-api-server обслуживает gRPC API, хранит записи в PostgreSQL, выбирает Worker и координирует переходы жизненного цикла. На ноде atelet (DaemonSet) управляет образами и snapshots, а ateworker внутри Worker Pod выполняет операции sandbox-runtime. atunnel обеспечивает сетевой путь к Actor. atenet-router маршрутизирует входящие HTTP-запросы и инициирует активацию; atenet-egress контролирует исходящий трафик.

Допустим, Kubernetes уже разместил два Worker Pod. На каждом для Actors доступны 8 CPU, 32 GiB памяти и 20 мест. Все Actors совместимы с обоими Workers, каждый запрашивает 1 CPU и 512 MiB памяти и работает в своём sandbox. Если выделять CPU каждому Actor в полном объёме, на одном Worker поместятся восемь активных Actors. Вместе они займут все 8 CPU и только 4 GiB памяти.

Когда активны 16 Actors, на каждом Worker остаются 28 GiB памяти и 12 свободных мест. Но для 17-го Actor планировщику нужен Worker хотя бы с одним свободным CPU. Пока один из Actors не освободит CPU или в пуле не появится дополнительная ёмкость, разместить его негде.

## Жизненный цикл и состояние

Рассмотрим stateful HTTP-бота. При создании ActorTemplate Substrate обычно готовит Golden Snapshot: исходное состояние приложения после инициализации. Затем создаётся логический экземпляр Actor. Когда ему нужен вычислительный ресурс, API планирует его на совместимый Worker.

![После создания Actor находится в состоянии SUSPENDED. При активации он проходит через RESUMING в RUNNING, а при сохранении снимка через SUSPENDING возвращается в SUSPENDED.](images/actor-state-cycle.png)

*Один и тот же Actor может пройти этот цикл много раз. Шаблон нужен при создании экземпляра.*

Когда пользователь или оркестратор вызывает `SuspendActor`, runtime сохраняет состояние Actor и освобождает его место на Worker. Если затем приходит HTTP-запрос к этому Actor, `atenet-router` определяет его по имени и atespace и вызывает `ResumeActor`. Планировщик выбирает совместимый Worker, а после восстановления router передаёт запрос приложению. При следующей активации Actor может оказаться на другом Worker.

### Три уровня snapshot fidelity

В Counter Demo каждый POST увеличивает три счётчика. Один хранится в памяти процесса (`memory`), второй — в файле в сохраняемом каталоге DurableDir (`file`), третий — в файле в корневой файловой системе контейнера (`rootfs`). У нового Actor после первого POST все три равны 1. Приостановим Actor и отправим второй POST. Сохранённый счётчик вырастет до 2, а тот, который начал отсчёт заново, покажет 1.

| Фактический уровень снимка | Что восстанавливается | `memory` | `file` | `rootfs` |
| --- | --- | ---: | ---: | ---: |
| `VOLUMES` | Содержимое DurableDir. Процесс запускается заново. | 1 | 2 | 1 |
| `ROOTFS` | Содержимое DurableDir и изменения rootfs. Процесс запускается заново. | 1 | 2 | 2 |
| `MEMORY` | Содержимое DurableDir, изменения rootfs и память процесса. Процесс продолжает работу. | 2 | 2 | 2 |

`preferredFidelity` задаёт верхнюю границу, а не безусловную гарантию: если при создании снимка не удалось сохранить все запрошенные данные, фактический [уровень снимка](https://github.com/agent-substrate/substrate/blob/main/docs/reference/glossary.md) может оказаться ниже. Golden Snapshot можно отключить. Last Snapshot — последнее сохранённое состояние конкретного Actor. Tag — отдельная долговечная именованная запись snapshot.

### Сохранение на диск не равно транзакции

Допустим, клиент отправил POST и получил значение 2. Затем оператор приостановил Actor. По умолчанию suspend завершается, как только на ноде готов локальный снимок, а выгрузка в объектное хранилище идёт в фоне. Если нода вместе с диском потеряна до окончания выгрузки, другой Worker может остаться без снимка со значением 2, хотя клиент уже получил ответ на POST.

С флагом `--mode=sync` команда suspend сообщает об успехе только после выгрузки снимка. Если нода потеряна после такого ответа, снимок со значением 2 уже есть в объектном хранилище. Эта гарантия касается состояния самого Actor. После восстановления приложению может понадобиться заново открыть TCP-соединение или обновить истёкшую сессию. Отдельно учитывайте внешние эффекты — например, платёж во внешней системе мог уже пройти, и для его безопасного повтора нужен ключ идемпотентности.

## Изоляция, сеть и идентичность

Для [изоляции каждого Actor](https://github.com/agent-substrate/substrate/blob/main/docs/security/security.md) Agent Substrate запускает его в отдельном sandbox на базе gVisor или microVM.

| Runtime | Принцип | Что проверить |
| --- | --- | --- |
| gVisor | Userspace-ядро, которое реализует Linux syscall-интерфейс и ограничивает прямой контакт с ядром хоста. | Совместимость syscalls, checkpoint/restore, производительность I/O. |
| microVM | Лёгкая виртуальная машина с гостевым ядром; в Substrate используется Cloud Hypervisor. | Доступность `/dev/kvm`, поддержка платформы, стоимость и время восстановления. |

### Почему ServiceAccount Worker недостаточен

Допустим, один Worker по очереди или одновременно обслуживает агента GitHub и агента чтения метрик. Если оба просто унаследуют ServiceAccount Pod, границы их прав станут слишком грубыми. В Substrate идентичность привязана к Actor и atespace; сеть и выдача credentials контролируются за пределами недоверенного кода. Компоненты платформы также используют mTLS и pod certificates для собственной аутентификации.

![Входящий HTTP-запрос идёт через atenet-router и atunnel к Actor. Запрос от Actor к внешнему API проходит через atunnel и atenet-egress, который проверяет правила доступа.](images/actor-network-path.png)

*Красным показан запрос клиента к агенту, зелёным — запрос самого агента к внешнему API. Пунктиром отмечены обращения к API Substrate и провайдеру учётных данных.*

Egress gateway проверяет правила исходящего доступа и может подставлять credentials в разрешённые запросы. Kubernetes credential provider — один из способов получить секрет из Kubernetes согласно настроенной namespace policy. Сам агент не должен получать долгоживущие API-ключи просто как переменные окружения.

### Модель угроз для эксплуатации

Изоляция уменьшает последствия компрометации, но не превращает агента в доверенную сущность. Prompt injection всё равно может заставить приложение злоупотребить разрешённым API. Политики нужны на уровне действий, а не только доменов: read-only по умолчанию, короткоживущие полномочия, отдельное подтверждение изменений, аудит Actor identity. Snapshots тоже содержат потенциально чувствительные данные: их необходимо шифровать, ограничивать доступ и удалять по политике хранения.

## Когда это выгодно

Substrate имеет смысл, когда многие приложения существуют логически, но лишь небольшая доля активна одновременно, и восстановление состояния важнее простого старта нового процесса. Рассмотрим условный пример: 1 000 независимых ботов с потребностью 256 MiB на активный экземпляр и 5% одновременной активности.

| Вариант | Упрощённый расчёт | Память |
| --- | --- | --- |
| Постоянные Pods | 1 000 × 256 MiB | 250 GiB |
| Пул активных слотов | 50 × 256 MiB | 12,5 GiB |
| Пул с запасом 25% | 63 × 256 MiB | 15,75 GiB |

Это модель размера активных слотов, а не расчёт количества Worker Pods: Worker может обслуживать несколько Actors. Не учтены sandbox overhead, control plane, резервирование, диски, object storage, кеши и сеть. Экономия зависит от фактической одновременности и размера состояния, а не от количества зарегистрированных ботов.

### Сравнение с существующими подходами

| Подход | Когда выбрать | Ограничение |
| --- | --- | --- |
| Deployment | Постоянный API, long polling, фоновые соединения. | Простой занимает ресурсы. |
| Job / CronJob | Периодические или конечные задачи. | Состояние между запусками — ответственность приложения. |
| KEDA / Knative | Event-driven, stateless, scale-to-zero. | Нет штатного восстановления RAM процесса. |
| Agent Substrate | Изолированные stateful-сессии и большое число спящих экземпляров. | Новый control plane, snapshots и дополнительные зависимости. |
| Temporal | Долговечные workflows, ожидание согласований, retries. | Сохраняет историю workflow, а не RAM произвольного процесса. |

### Десятки разных ботов: не нужно всё переносить

Webhook-боты и рабочие окружения разработки — хорошие кандидаты. Парсеры по расписанию часто проще запускать CronJob. Торговый бот или long-polling процесс, требующий непрерывной реакции, логичнее оставить в Deployment. Substrate не гарантирует автоматическое пробуждение от произвольного внешнего события: нужен поддерживаемый входящий маршрут или внешний планировщик, который активирует Actor.

## Практика: локальный kind

Начать лучше с [Counter Demo](https://github.com/agent-substrate/substrate/tree/main/demos/counter) из [репозитория Agent Substrate](https://github.com/agent-substrate/substrate). Он демонстрирует состояние RAM, rootfs и durable volume без подключения LLM. Для Mac ARM64 разумный первый выбор — gVisor. Согласно [руководству по установке](https://github.com/agent-substrate/substrate/blob/main/docs/guides/operator-install.md), нужен Kubernetes 1.36 или новее. В версии 1.36 нужно включить feature gates для сертификатов и trust bundles, а в 1.37 они включены по умолчанию. k3d отдельно не проверен.

### Шаг 1. Установить систему

Примеры вывода ниже составлены по исходникам Counter Demo и плагина `kubectl ate` из [коммита `2ca9b6e22`](https://github.com/agent-substrate/substrate/commit/2ca9b6e22e656fe6e4d0948f2298a6ab49bf42c3). В длинных таблицах и YAML я оставил только нужные для проверки поля. Имена Pods и время их работы в примерах условные.

```bash
# Скачиваем исходники и переходим в каталог со скриптами установки.
git clone https://github.com/agent-substrate/substrate.git
cd substrate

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

Проверим, что Kubernetes завершил развёртывание API-сервера Substrate.

```bash
# Ждём готовности реплик ate-api-server.
kubectl rollout status deployment/ate-api-server -n ate-system
```

```text
deployment "ate-api-server" successfully rolled out
```

Для воспроизводимого теста зафиксируйте commit или release. Перед запуском команд проверьте kube-context и требования выбранной версии. Локальный installer может собирать образы через ko и использовать локальный registry. Для production существуют отдельные требования к инфраструктуре и безопасности.

### Шаг 2. Развернуть шаблон и создать Actor

```bash
# Создаём пул и шаблон счётчика и ждём готовности Golden Snapshot.
go run ./cmd/ate-setup deploy demo counter

# Смотрим в API Kubernetes, как описан WorkerPool демо.
kubectl get workerpools -n ate-demo-counter -o yaml
```

В списке `items` найдите пул `counter`. В этом примере Kubernetes должен запустить три Worker Pod с поддержкой gVisor.

```yaml
items:
- kind: WorkerPool
  metadata:
    labels:
      workload: counter
    name: counter
    namespace: ate-demo-counter
  spec:
    replicas: 3
    sandboxClasses:
    - name: gvisor
```

```bash
# Проверяем в столбце READY, готовы ли контейнеры в Worker Pods.
kubectl get pods -n ate-demo-counter
```

```text
NAME                       READY   STATUS    RESTARTS   AGE
counter-76d846d9c5-4kz7m   1/1     Running   0          42s
counter-76d846d9c5-8pwx2   1/1     Running   0          42s
counter-76d846d9c5-t9qnl   1/1     Running   0          42s
```

Все три Pod готовы. Теперь посмотрим, видит ли их планировщик Substrate.

```bash
# Проверяем, какие Workers уже зарегистрированы в Substrate.
kubectl ate get workers
```

```text
POOL      STATE                 POD
counter   WORKER_STATE_ACTIVE   ate-demo-counter/counter-76d846d9c5-4kz7m
counter   WORKER_STATE_ACTIVE   ate-demo-counter/counter-76d846d9c5-8pwx2
counter   WORKER_STATE_ACTIVE   ate-demo-counter/counter-76d846d9c5-t9qnl
```

В столбце `POD` после имени namespace идут те же имена, что и в выводе `kubectl get pods`. По ним можно сопоставить каждый Worker с конкретным Pod.

```bash
# Проверяем, как шаблон выбирает Workers и какой снимок запрашивает.
kubectl ate get actor-template counter -a ate-demo-counter -o yaml
```

```yaml
metadata:
  atespace: ate-demo-counter
  name: counter
snapshotConfig:
  preferredFidelity: SNAPSHOT_FIDELITY_MEMORY
workerSelector:
  matchLabels:
    workload: counter
```

Обратите внимание на `workload: counter`. В WorkerPool мы видели эту метку в `metadata.labels`, а здесь она входит в `workerSelector`. Так шаблон выбирает подходящих Workers. Поле `preferredFidelity` задаёт желаемый уровень снимка — в нашем случае с памятью процесса.

Флаг `-n ate-demo-counter` выбирает Kubernetes namespace, а `-a ate-demo-counter` — Atespace в API Substrate. В демо они называются одинаково.

Теперь создайте Actor по этому шаблону.

```bash
# Создаём отдельный экземпляр счётчика из шаблона counter.
kubectl ate create actor my-counter-1 \
  -a ate-demo-counter --template counter
```

```text
NAME           STATE                   WORKER POD
my-counter-1   ACTOR_STATE_SUSPENDED   <none>
```

Actor уже создан. Пока он приостановлен, за ним не закреплён Worker Pod, поэтому в столбце `WORKER POD` стоит `<none>`.

```bash
# Открываем локальный порт 8000 для запросов к этому Actor.
kubectl ate proxy actor my-counter-1 -a ate-demo-counter
```

```text
Proxying 127.0.0.1:8000 -> ate-demo-counter/my-counter-1:80
```

Proxy продолжит работать в этом терминале. Когда появится эта строка, переходите во второй терминал.

### Шаг 3. Проверить сохранение состояния

```bash
# Добавляем плагин в PATH и во втором терминале.
export PATH="$(go env GOPATH)/bin:$PATH"

# Первый POST к новому Actor увеличивает все три счётчика до 1.
curl -X POST http://localhost:8000
```

```text
preserved memory count: 1 | preserved file counter: 1 | preserved rootfs counter: 1
```

```bash
# Запоминаем имя Worker Pod в столбце WORKER POD.
kubectl ate get actor my-counter-1 -a ate-demo-counter
```

```text
NAME           STATE                 WORKER POD
my-counter-1   ACTOR_STATE_RUNNING   ate-demo-counter/counter-76d846d9c5-4kz7m
```

Первый запрос активировал Actor. Теперь он работает на одном из трёх Pods, которые мы видели в пуле `counter`.

```bash
# Приостанавливаем Actor и ждём выгрузки снимка в объектное хранилище.
kubectl ate suspend actor my-counter-1 -a ate-demo-counter --mode=sync
```

```text
NAME           STATE                   WORKER POD
my-counter-1   ACTOR_STATE_SUSPENDED   <none>
```

Состояние снова `ACTOR_STATE_SUSPENDED`. На этот раз у Actor есть снимок с результатом первого запроса.

```bash
# Отправляем второй POST. Маршрутизатор сам запросит восстановление Actor.
curl -X POST http://localhost:8000
```

```text
preserved memory count: 2 | preserved file counter: 2 | preserved rootfs counter: 2
```

Все три счётчика продолжили отсчёт. Если увидите `1 / 2 / 2`, значит, оба файла сохранились, а счётчик в памяти начал с нуля. Сопоставьте свой результат с [таблицей уровней снимка](#три-уровня-snapshot-fidelity).

```bash
# Сравниваем WORKER POD с первым выводом. Worker мог измениться.
kubectl ate get actor my-counter-1 -a ate-demo-counter
```

```text
NAME           STATE                 WORKER POD
my-counter-1   ACTOR_STATE_RUNNING   ate-demo-counter/counter-76d846d9c5-8pwx2
```

В этом примере первый запрос обслужил Pod с суффиксом `4kz7m`, а второй — `8pwx2`. Планировщик мог выбрать и прежний Worker. Чтобы проверить сохранность состояния, сравните значения счётчиков в двух ответах.

После эксперимента вернитесь в первый терминал, остановите proxy сочетанием Ctrl+C и удалите ресурсы демо.

```bash
# Удаляем созданный нами экземпляр счётчика.
kubectl ate delete actor my-counter-1 -a ate-demo-counter
```

```text
actor "my-counter-1" deleted
```

```bash
# Удаляем ресурсы, которые установила команда deploy demo counter.
go run ./cmd/ate-setup delete demo counter
```

## Эксплуатация и отказоустойчивость

Для SRE новая платформа добавляет как минимум три отдельных домена отказа: инфраструктуру Worker Pods, control plane с БД и хранение snapshots. Ready у системных Pods ещё не доказывает, что пользовательские Actors успешно восстанавливаются.

### Что мониторить

| Сигнал | Что измеряет и зачем |
| --- | --- |
| Activation latency (p50/p95/p99) | От запроса на пробуждение до готовности Actor; отдельно кеш и remote restore. |
| Activation errors / saturation | Ошибки восстановления, очередь активаций, занятая ёмкость Workers. |
| Snapshot duration / upload lag | Скорость checkpoint и окно риска потери последнего состояния. |
| Snapshot storage | Объём, скорость чтения/записи, ошибки, доступность и стоимость. |
| PostgreSQL / API | Latency RPC, ошибки транзакций, доступность, блокировки, backup/restore. |
| Actor-level telemetry | Логи, трейсы, audit с Actor ID и atespace, а не только метка Pod. |
| End-to-end success | Проверка реального создания, запроса, suspend и resume Actor. |

### Типичный сбой локальной установки

При первом развёртывании время pull образов может превышать timeout ожидания rollout. Например, если installer ожидал 60 секунд, а образ credential provider загрузился лишь через 160 секунд, команда завершится ошибкой, хотя Kubernetes позже доведёт Deployment до Ready. Не удаляйте кластер сразу: проверьте Events, статусы и логи.

```bash
# Находим Pod, который ещё не готов, и смотрим, на какой ноде он запущен.
kubectl -n ate-system get pods -o wide

# По событиям Pulling, Pulled и Failed выясняем, удалось ли загрузить образ.
kubectl -n ate-system get events --sort-by=.lastTimestamp

# Если контейнер провайдера уже запустился, ищем ошибку в последних 80 строках лога.
kubectl -n ate-system logs deployment/k8s-credential-provider --tail=80

# Проверяем, созданы ли конфигурации для sandbox runtime.
kubectl get sandboxconfigs

# Ищем WorkerPool во всех пространствах имён кластера.
kubectl get workerpools -A
```

### Что проверить перед production

Проведите тесты отказа Worker и ноды во время sync/async suspend, восстановления после сбоя PostgreSQL и object storage, обновления runtime и ActorTemplate, насыщения пула и ротации credentials. Определите допустимые RPO/RTO для состояния Actor. Не считайте снимок памяти заменой резервному копированию или durable workflow.

Целевой SLO — способность принять запрос и восстановить правильный Actor, а не просто процент Running Pods.

## Следующий уровень платформы

Представим универсальную платформу для независимых ботов. Kubernetes продолжает управлять сетями, нодами, ресурсами и обычными workloads. Substrate подключается как один из execution engines, а не как обязательная среда для всех приложений.

![Общий API платформы управляет постоянными сервисами в Deployment, фоновыми задачами в CronJob и Job и сессиями агентов в Agent Substrate.](images/bot-platform.png)

После Counter Demo можно запустить [Multi-Template](https://github.com/agent-substrate/substrate/tree/main/demos/multi-template) и посмотреть, как разные приложения используют общий WorkerPool. Затем стоит измерить накладные расходы для собственных OCI-образов, проверить совместимость браузера или CLI-агента и сравнить с обычным Kubernetes Deployment. Если экономия ресурсов не перекрывает дополнительную сложность, использовать Substrate для этой нагрузки необязательно.

Вывод: Pod остаётся фундаментом вычислений. Actor добавляет отдельную абстракцию идентичности, сохранения состояния и планирования для workloads, которые не обязаны непрерывно работать.

## Источники и документация

- [Is a Pod the right deployment unit for an AI agent?](https://www.cncf.io/blog/2026/07/14/is-a-pod-the-right-deployment-unit-for-an-ai-agent/) — Lin Sun, CNCF, 14 июля 2026 года.
- [Архитектура Agent Substrate](https://github.com/agent-substrate/substrate/blob/main/docs/concepts/architecture.md)
- [Глоссарий проекта](https://github.com/agent-substrate/substrate/blob/main/docs/reference/glossary.md)
- [Stateful Counter Demo](https://github.com/agent-substrate/substrate/tree/main/demos/counter)
- [Модель безопасности Agent Substrate](https://github.com/agent-substrate/substrate/blob/main/docs/security/security.md)
- [Репозиторий Agent Substrate](https://github.com/agent-substrate/substrate)
- [Руководство по установке](https://github.com/agent-substrate/substrate/blob/main/docs/guides/operator-install.md)
- [Multi-Template Demo](https://github.com/agent-substrate/substrate/tree/main/demos/multi-template)

Документация проекта сверена 12 декабря 2026 г. Ветка main развивается; команды и API необходимо сверять с конкретной версией.

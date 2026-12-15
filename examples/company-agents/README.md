# Два агента на одном Worker

Учебный пример к статье об Agent Substrate. В образ поддержки попадает карточка вымышленного заказа, в образ агента релизов — отчёт CI. Оба используют один Python-сервер. Он хранит историю и случайную метку сеанса в памяти. Клиент запускается на один вопрос и обращается к локальной модели через Chat Completions с поддержкой вызова инструментов.

Нужны Docker, kubectl с плагином kubectl-ate, jq, column, Python 3 и локальная модель. Для установки Substrate нужна среда Go. Подготовьте выделенный kind-kind с gVisor, реестром localhost:5001 и демо counter по [инструкции проверенной версии](https://github.com/agent-substrate/substrate/blob/2ca9b6e22e656fe6e4d0948f2298a6ab49bf42c3/docs/get-started/quickstart.md). Скрипт создания kind пересоздаёт одноимённый кластер. Лаборатория использует локальную учебную идентичность ate-client.

Из этого каталога выполните один раз `bash setup.sh`. Он создаст namespace company-agents-lab, пул teams с одной репликой и два atespace, lab-support и lab-release. Эти имена должны быть свободны. Стандартный пул counter нужен только как источник образа Worker.

Откройте два терминала и оставьте в них прокси.

```bash
kubectl ate --context kind-kind proxy actor case-42 18439:8080 -a lab-support
```

```bash
kubectl ate --context kind-kind proxy actor build-718 18440:8080 -a lab-release
```

В третьем терминале задайте MODEL и MODEL_PORT для своего сервера (проверено с Qwen3.8-27B-oQ4e-mtp в MLX LM). Пройдите цикл последовательно.

```bash
export MODEL=default_model MODEL_PORT=18438
python3 ask.py 18439 'Где заказ O-1042?'
bash status.sh
kubectl ate --context kind-kind suspend actor case-42 -a lab-support --mode=sync
bash status.sh
python3 ask.py 18440 'Почему упала сборка B-718?'
bash status.sh
kubectl ate --context kind-kind suspend actor build-718 -a lab-release --mode=sync
python3 ask.py 18439 'Напомни трек-номер этого заказа.'
bash status.sh
```

Сверьте метку поддержки в первом и последнем ответах. Если вызов к модели оборвался, уже разбуженный Actor занимает Worker. Проверьте status.sh и поставьте его на паузу перед обращением к другому. В конце остановите оба прокси (Ctrl+C) и выполните `bash cleanup.sh` для удаления созданных учебных сеансов, шаблонов, пространств и namespace. Реестр и базовый стенд остаются доступны.

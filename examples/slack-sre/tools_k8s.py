"""MCP через stdio. Все параметры kubectl заданы сервером."""
import json
import subprocess

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("checkout", log_level="ERROR")


def read(*args):
    cmd = ["kubectl", "--context", "kind-kind", "-n", "sre-lab",
           "--as=system:serviceaccount:sre-lab:sre-reader",
           "get", *args, "-o", "json"]
    return json.loads(subprocess.check_output(cmd, timeout=15))


@mcp.tool()
def ready_endpoints() -> dict:
    """Число готовых IP-адресов у Service checkout и его порты в EndpointSlice."""
    slices = read("endpointslices", "-l", "kubernetes.io/service-name=checkout")
    ips = {ip for item in slices["items"] for ep in item.get("endpoints") or []
           if ep.get("conditions", {}).get("ready") is True
           for ip in ep["addresses"]}
    ports = {p["port"] for item in slices["items"] for p in item.get("ports") or []
             if p.get("port") is not None}
    return {"ready_addresses": len(ips), "ports": sorted(ports)}


@mcp.tool()
def service_selector() -> dict:
    """Селектор Service checkout. Для попадания в Service должны совпасть все метки."""
    return read("service", "checkout")["spec"]["selector"]


@mcp.tool()
def service_ports() -> dict:
    """Как Service checkout сопоставляет входной порт и targetPort приложения."""
    ports = read("service", "checkout")["spec"]["ports"]
    return {"ports": [{"port": p["port"], "targetPort": p["targetPort"]} for p in ports]}


@mcp.tool()
def pod_health() -> dict:
    """Существующие Pod приложения checkout, их метки, готовность и перезапуски."""
    pods = read("pods", "-l", "app=checkout")
    items = []
    for pod in pods["items"]:
        if pod["metadata"].get("deletionTimestamp"):
            continue
        ready = any(c["type"] == "Ready" and c["status"] == "True"
                    for c in pod["status"].get("conditions", []))
        labels = {k: v for k, v in pod["metadata"]["labels"].items()
                  if k in {"app", "track"}}
        restarts = sum(c["restartCount"] for c in pod["status"].get("containerStatuses", []))
        items.append({"ready": ready, "labels": labels, "restarts": restarts})
    return {"pods": items}


@mcp.tool()
def deployment_status() -> dict:
    """Сколько реплик задано в Deployment checkout и сколько запущено и готово."""
    deploy = read("deployment", "checkout")
    status = deploy.get("status", {})
    return {"desired": deploy["spec"]["replicas"], "current": status.get("replicas", 0),
            "ready": status.get("readyReplicas", 0)}


if __name__ == "__main__":
    mcp.run(transport="stdio")

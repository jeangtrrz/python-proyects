#!/usr/bin/env python3
"""Exporta rutas estáticas desde Cisco FMC a un archivo CSV."""

import csv
import getpass
import json
import logging
import os
import urllib3
import requests

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")


def prompt_value(prompt, default=None, secret=False):
    if secret:
        value = getpass.getpass(prompt + (f" [{default}] " if default else " "))
    else:
        value = input(prompt + (f" [{default}] " if default else " "))
    if not value:
        return default
    return value


def get_auth_token(host, username, password):
    url = f"https://{host}/api/fmc_platform/v1/auth/generatetoken"
    headers = {"cache-control": "no-cache"}
    response = requests.post(url, headers=headers, auth=(username, password), verify=False, timeout=60)
    response.raise_for_status()

    token = response.headers.get("X-auth-access-token")
    if not token:
        raise RuntimeError("No se recibió el token de autenticación desde el FMC")
    return token


def get_domain_uuid(host, token):
    url = f"https://{host}/api/fmc_platform/v1/info/domain"
    headers = {"X-auth-access-token": token}
    response = requests.get(url, headers=headers, verify=False, timeout=60)
    response.raise_for_status()

    data = response.json()
    if isinstance(data, dict):
        for key in ("uuid", "id", "domainUUID"):
            value = data.get(key)
            if value:
                return str(value)
        items = data.get("items")
        if isinstance(items, list) and items:
            first = items[0]
            if isinstance(first, dict):
                for key in ("uuid", "id", "domainUUID"):
                    value = first.get(key)
                    if value:
                        return str(value)

    if isinstance(data, list) and data:
        first = data[0]
        if isinstance(first, dict):
            for key in ("uuid", "id", "domainUUID"):
                value = first.get(key)
                if value:
                    return str(value)

    raise RuntimeError("No se pudo determinar el UUID del dominio del FMC")


def get_paginated_items(base_url, headers, params=None):
    results = []
    offset = 0
    limit = 1000

    while True:
        query = {"limit": str(limit), "offset": str(offset)}
        if params:
            query.update(params)

        response = requests.get(base_url, headers=headers, params=query, verify=False, timeout=60)
        response.raise_for_status()
        payload = response.json()

        items = payload.get("items", [])
        if not items:
            break

        results.extend(items)

        paging = payload.get("paging", {})
        pages = int(paging.get("pages", 1))
        if pages <= 1:
            break

        offset += limit
        if offset >= pages * limit:
            break

    return results


def find_first_value(node, keys):
    if isinstance(node, dict):
        for key in keys:
            value = node.get(key)
            if isinstance(value, str) and value.strip():
                return value
            if isinstance(value, (dict, list)):
                found = find_first_value(value, keys)
                if found:
                    return found
        for child in node.values():
            found = find_first_value(child, keys)
            if found:
                return found
    elif isinstance(node, list):
        for item in node:
            found = find_first_value(item, keys)
            if found:
                return found
    return None


def collect_values(node, keys):
    values = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key in keys:
                if isinstance(value, str) and value.strip():
                    values.append(value.strip())
                elif isinstance(value, (dict, list)):
                    values.extend(collect_values(value, keys))
            elif isinstance(value, (dict, list)):
                values.extend(collect_values(value, keys))
    elif isinstance(node, list):
        for item in node:
            values.extend(collect_values(item, keys))
    return values


def get_route_network(route_detail):
    if not isinstance(route_detail, dict):
        return None

    networks = []
    selected = route_detail.get("selectedNetworks")
    if isinstance(selected, list):
        for net in selected:
            if isinstance(net, dict):
                name = net.get("name") or net.get("value") or net.get("id")
                if isinstance(name, str) and name.strip():
                    networks.append(name.strip())
            elif isinstance(net, str) and net.strip():
                networks.append(net.strip())

    if not networks:
        network_value = route_detail.get("network")
        if isinstance(network_value, str) and network_value.strip():
            networks.append(network_value.strip())
        elif isinstance(network_value, (dict, list)):
            networks.extend(
                collect_values(network_value, ["value", "name", "prefix", "cidr", "ipAddress", "address", "network"])
            )

    destination_value = route_detail.get("destination")
    if not networks and isinstance(destination_value, str) and destination_value.strip():
        networks.append(destination_value.strip())
    elif not networks and isinstance(destination_value, (dict, list)):
        networks.extend(
            collect_values(destination_value, ["value", "name", "prefix", "cidr", "ipAddress", "address", "network"])
        )

    if not networks:
        networks = collect_values(route_detail, ["network", "destination", "prefix", "cidr", "ipv4Network", "ipv6Network", "value"])

    unique_networks = []
    for net in networks:
        if net and net not in unique_networks:
            unique_networks.append(net)

    return ", ".join(unique_networks) if unique_networks else None


def fetch_route_detail(route, headers):
    if not isinstance(route, dict):
        return route

    self_link = route.get("links", {}).get("self")
    if not self_link:
        return route

    try:
        response = requests.get(self_link, headers=headers, verify=False, timeout=60)
        response.raise_for_status()
        detail = response.json()
        if isinstance(detail, dict):
            return detail
    except requests.RequestException:
        logging.warning("No se pudo obtener detalle de la ruta %s", self_link)

    return route


def export_static_routes(host, token, domain_uuid, output_file):
    headers = {
        "X-auth-access-token": token,
        "cache-control": "no-cache",
    }

    devices_url = f"https://{host}/api/fmc_config/v1/domain/{domain_uuid}/devices/devicerecords"
    devices = get_paginated_items(devices_url, headers)

    if not devices:
        raise RuntimeError("No se encontraron dispositivos en el FMC")

    rows = []
    for device in devices:
        device_id = device.get("id")
        device_name = device.get("name") or device_id or "N/A"
        if not device_id:
            continue

        routes_url = f"https://{host}/api/fmc_config/v1/domain/{domain_uuid}/devices/devicerecords/{device_id}/routing/staticroutes"
        try:
            routes = get_paginated_items(routes_url, headers)
        except requests.HTTPError as exc:
            logging.warning("No se pudieron recuperar rutas para el dispositivo %s: %s", device_name, exc)
            continue

        for route in routes:
            route_detail = fetch_route_detail(route, headers)
            route_id = route_detail.get("id", "N/A")
            route_name = route_detail.get("name") or route_detail.get("routeName") or route_id
            route_type = route_detail.get("type", route.get("type", "staticroute"))
            network_value = get_route_network(route_detail)
            destination = find_first_value(route_detail, ["destination", "prefix", "cidr", "ipv4Network", "ipv6Network", "value"])
            gateway = find_first_value(route_detail, ["gateway", "gatewayAddress", "nextHop", "nextHopAddress", "ipAddress", "address", "nextHopAddress"])
            interface_name = find_first_value(route_detail, ["interfaceName", "interface", "ifName", "name"])
            metric = route_detail.get("metric") or route_detail.get("distance") or route_detail.get("routeMetric")
            enabled = route_detail.get("enabled") if route_detail.get("enabled") is not None else route_detail.get("status")
            route_json = json.dumps(route_detail, ensure_ascii=False, sort_keys=True)

            rows.append(
                {
                    "device_name": device_name,
                    "device_id": device_id,
                    "route_id": route_id,
                    "route_name": route_name,
                    "route_type": route_type,
                    "network": network_value or "",
                    "destination": destination or "",
                    "gateway": gateway or "",
                    "interface": interface_name or "",
                    "metric": metric or "",
                    "enabled": enabled if enabled is not None else "",
                    "raw_json": route_json,
                }
            )

    output_dir = os.path.dirname(os.path.abspath(output_file)) or "."
    os.makedirs(output_dir, exist_ok=True)

    with open(output_file, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "device_name",
                "device_id",
                "route_id",
                "route_name",
                "route_type",
                "network",
                "destination",
                "gateway",
                "interface",
                "metric",
                "enabled",
                "raw_json",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    return rows


def main():
    print("======================================")
    print("=   Cisco FMC Static Routes Export   =")
    print("======================================")

    host = prompt_value("Ingrese la IP o hostname del FMC")
    username = prompt_value("Ingrese el usuario API del FMC")
    password = prompt_value("Ingrese la contraseña del FMC", secret=True)
    domain_uuid = prompt_value("Ingrese el UUID del dominio (opcional)", default="")
    output_file = prompt_value("Ruta del archivo CSV", default="fmc_static_routes_export.csv")

    if not host or not username or not password:
        raise SystemExit("Faltan datos de autenticación")

    token = get_auth_token(host, username, password)

    if not domain_uuid:
        domain_uuid = get_domain_uuid(host, token)

    rows = export_static_routes(host, token, domain_uuid, output_file)
    print(f"Se exportaron {len(rows)} rutas estáticas en: {output_file}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nOperación cancelada por el usuario")
    except Exception as exc:  # pragma: no cover - CLI error handling
        logging.exception("Error al exportar rutas estáticas: %s", exc)
        raise SystemExit(1)

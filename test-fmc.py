#!/usr/bin/python
# =====================================================================================================================
#
# Overview: This script deletes objects out of Cisco FMC utilizing the built-in API or exports them to a CSV file.
#
# Usage:    Run python <script_name> 
#
# Use script at your own risk, and no warranties are inferred or granted. 
# =====================================================================================================================
import requests  # type: ignore
import json
import logging
import urllib3  # type: ignore
import csv

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
logging.basicConfig(filename='response.log', level=logging.DEBUG)
requests_log = logging.getLogger("requests.packages.urllib3")
requests_log.setLevel(logging.INFO)
requests_log.propagate = True

print("======================================")
print("=      Cisco Firepower API           =")
print("=   Object Delete / Export script    =")
print("=     Use at your own Risk!          =")
print("======================================")

# Interactive Input of FMC and login
user1 = input("Enter your FMC api username: ")
pass1 = input("Enter your FMC password: ")
ipaddr = input("Enter the IP address of Firepower Management Center: ")
print("Enter the object type to process?")
print("1. networks")
print("2. ports")
print("3. hosts")
print("4. network groups")
print("5. port groups")
print("6. address ranges")

while True:
        try:
            question = int(input('Options(1,2,3,4,5,6)?'))
        except ValueError:
            print("Sorry, that is an invalid option.")
            continue

        if question == 1:
            fmcobj = 'networks'
            break
        elif question == 2:
            fmcobj = 'ports'
            break
        elif question == 3:
            fmcobj = 'hosts'
            break
        elif question == 4:
            fmcobj = 'networkgroups'
            break   
        elif question == 5:
            fmcobj = 'portobjectgroups'
            break   
        elif question == 6:
            fmcobj = 'ranges'
            break   
        else:
            print('That\'s not an option!')
            continue

url = "https://%s/api/fmc_platform/v1/auth/generatetoken" % ipaddr

headers = {
    'cache-control': "no-cache",
    'postman-token': "ff30c506-4739-9d4d-2e53-0dc7efc2036a"
}

response = requests.request("POST", url, headers=headers, auth=(user1, pass1), verify=False)

# Authenticates token used in additional HTTPS CRUD request
auth = response.headers['X-auth-access-token']

url = "https://%s/api/fmc_config/v1/domain/e276abec-e0f2-11e3-8169-6d9ed49b625f/object/%s" % (ipaddr, fmcobj)

querystring = {"limit": "1000"}

headers = {
    'x-auth-access-token': auth,
    'cache-control': "no-cache",
    'postman-token': "ff30c506-4739-9d4d-2e53-0dc7efc2036a"
}

# Get all objects type based on user response from FMC[cite: 1]
response = requests.request("GET", url, headers=headers, params=querystring, verify=False)
results = []
raw = response.json()
offset = 0
pages = int(raw.get('paging', {}).get('pages', 1))

for _ in range(pages):
    querystring = {"offset": "%d" % offset, "limit": "1000"}
    response = requests.request("GET", url, headers=headers, params=querystring, verify=False)
    offset += 1000
    raw = response.json()
    for i in raw.get('items', []):
        results.append(i)

# ==========================================
# NUEVO MENÚ: Elegir entre Borrar o Exportar
# ==========================================
print("\n======================================")
print("=         Seleccione una opción:     =")
print("=  1. Borrar objetos no utilizados   =")
print("=  2. Guardar objetos en un CSV      =")
print("======================================")

while True:
    try:
        choice = int(input('Elige opción (1 o 2): '))
        if choice in [1, 2]:
            break
        else:
            print("Opción no válida. Ingresa 1 o 2.")
    except ValueError:
        print("Por favor, introduce un número válido.")

if choice == 1:
    # Lógica original de eliminación de objetos[cite: 1]
    def delobj(obj):
        global response
        global headers
        global ipaddr
        global user1
        global pass1
        netdel = response 
            
        for id in obj:
            if netdel.status_code != 401:
                url = id['links']['self']
                netdel = requests.request("DELETE", url, headers=headers, verify=False)
                print(id['name'], netdel)
                logging.info("%s Response: Status code: %d" % (id['name'], netdel.status_code))
            else:
                urlauth = "https://%s/api/fmc_platform/v1/auth/generatetoken" % ipaddr
                headers = {
                    'cache-control': "no-cache",
                    'postman-token': "ff30c506-4739-9d4d-2e53-0dc7efc2036a"
                }
                response = requests.request("POST", urlauth, headers=headers, auth=(user1, pass1), verify=False)
                auth = response.headers['X-auth-access-token']
                headers = {
                    'x-auth-access-token': auth,
                    'cache-control': "no-cache",
                    'postman-token': "ff30c506-4739-9d4d-2e53-0dc7efc2036a"
                }  
                netdel.status_code = 200

    delobj(results)

elif choice == 2:
    # Nueva opción: Exportar objetos recuperados a un archivo CSV
    def extract_value(node):
        if isinstance(node, dict):
            for key in ('value', 'port', 'host', 'ip', 'cidr', 'start', 'end', 'range', 'network', 'address', 'fqdn'):
                candidate = node.get(key)
                if isinstance(candidate, str) and candidate.strip():
                    return candidate

            if 'port' in node:
                candidate = node.get('port')
                if isinstance(candidate, dict):
                    nested = extract_value(candidate)
                    if nested:
                        return nested

            if 'value' in node:
                candidate = node.get('value')
                if isinstance(candidate, dict):
                    nested = extract_value(candidate)
                    if nested:
                        return nested

            for key in ('objects', 'literals'):
                items = node.get(key)
                if isinstance(items, list):
                    values = [extract_value(item) for item in items if isinstance(item, (dict, list))]
                    values = [v for v in values if isinstance(v, str) and v.strip()]
                    if values:
                        return ', '.join(values)

            for key in ('name',):
                candidate = node.get(key)
                if isinstance(candidate, str) and candidate.strip():
                    return candidate

            return None

        if isinstance(node, list):
            values = [extract_value(item) for item in node if isinstance(item, (dict, list))]
            values = [v for v in values if isinstance(v, str) and v.strip()]
            return ', '.join(values) if values else None

        return None

    def get_object_value(obj, obj_link):
        value = extract_value(obj)
        if obj_link:
            try:
                detail_response = requests.request('GET', obj_link, headers=headers, verify=False)
                if detail_response.status_code == 200:
                    detail_obj = detail_response.json()
                    value = extract_value(detail_obj) or value
            except Exception:
                pass
        return value or 'N/A'

    filename = f"fmc_{fmcobj}_export.csv"
    with open(filename, 'w', newline='', encoding='utf-8') as target:
        writer = csv.writer(target)
        writer.writerow(['ID', 'Name', 'Value', 'Type', 'Self Link'])

        for obj in results:
            obj_id = obj.get('id', 'N/A')
            obj_name = obj.get('name', 'N/A')
            obj_link = obj.get('links', {}).get('self', 'N/A')
            obj_type = obj.get('type', fmcobj)
            obj_value = get_object_value(obj, obj_link)
            writer.writerow([obj_id, obj_name, obj_value, obj_type, obj_link])

    print(f"\n¡Éxito! Los objetos se han guardado correctamente en el archivo: {filename}")

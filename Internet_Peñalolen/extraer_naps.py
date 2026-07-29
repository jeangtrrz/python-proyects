import zipfile
import xml.etree.ElementTree as ET
import os
import re

def extraer_cajas_kmz_a_archivo(ruta_kmz, archivo_salida):
    print(f"Abriendo archivo: {ruta_kmz}...")
    
    # 1. Abrir el KMZ como si fuera un ZIP
    with zipfile.ZipFile(ruta_kmz, 'r') as kmz:
        # Buscar el archivo KML adentro
        kml_filename = [f for f in kmz.namelist() if f.endswith('.kml')][0]
        
        with kmz.open(kml_filename, 'r') as kml_file:
            tree = ET.parse(kml_file)
            root = tree.getroot()

    # 2. El namespace oficial de Google Earth / KML
    ns = {'kml': 'http://www.opengis.net/kml/2.2'}
    
    cajas = []

    # 3. Buscar todos los "Placemark" (Los pines en el mapa)
    for placemark in root.findall('.//kml:Placemark', ns):
        # Obtener el nombre del NAP
        name_tag = placemark.find('kml:name', ns)
        nombre = name_tag.text if name_tag is not None else "NAP_Desconocido"
        
        # Extraer Nodo y CTO de la Descripción
        desc_tag = placemark.find('kml:description', ns)
        nodo_str = "N/A"
        cto_str = "N/A"
        
        if desc_tag is not None and desc_tag.text:
            # Buscar lo que está entre <b>Nodo:</b> y <br/>
            match_nodo = re.search(r'<b>Nodo:<\/b>\s*(.*?)<br\/>', desc_tag.text)
            if match_nodo:
                nodo_str = match_nodo.group(1).strip()
                
            # Buscar lo que está entre <b>CTO:</b> y <br/>
            match_cto = re.search(r'<b>CTO:<\/b>\s*(.*?)<br\/>', desc_tag.text)
            if match_cto:
                cto_str = match_cto.group(1).strip()

        # Buscar las coordenadas (Solo extraemos puntos, ignoramos trazos de fibra)
        coord_tag = placemark.find('.//kml:Point/kml:coordinates', ns)
        if coord_tag is not None:
            # En KML las coordenadas vienen "pegadas": longitud,latitud,altitud
            coordenadas = coord_tag.text.strip().split(',')
            if len(coordenadas) >= 2:
                lon = float(coordenadas[0])
                lat = float(coordenadas[1])
                # Guardamos todos los datos juntos
                cajas.append({
                    "nombre": nombre, 
                    "lat": lat, 
                    "lon": lon, 
                    "nodo": nodo_str, 
                    "cto": cto_str
                })

    # 4. Escribir el resultado en un archivo de texto en lugar de la terminal
    print(f"Se encontraron {len(cajas)} NAPs. Guardando datos en '{archivo_salida}'...")
    
    # Abrimos el archivo en modo escritura ('w') con codificación utf-8 (para tildes o eñes)
    with open(archivo_salida, 'w', encoding='utf-8') as f:
        f.write(f"// Se encontraron {len(cajas)} NAPs de HOLDCO.\n")
        f.write("const cajasHoldco = [\n")
        for caja in cajas:
            nombre_limpio = caja["nombre"].replace('"', '\\"')
            # Ahora el JS incluye nodo y cto!
            f.write(f'    {{ nombre: "{nombre_limpio}", lat: {caja["lat"]}, lon: {caja["lon"]}, nodo: "{caja["nodo"]}", cto: "{caja["cto"]}" }},\n')
        f.write("];\n")
        
    print("¡Proceso terminado con éxito! Ya puedes abrir el archivo de texto.")

# --- EJECUCIÓN ---
# Construir la ruta del archivo KMZ relativa al script
script_dir = os.path.dirname(os.path.abspath(__file__))
archivo_kmz = os.path.join(script_dir, 'Homepass_CTO_Región_Metropolitana_de_Santiago_Peñalolén_Completo.kmz')
archivo_salida = os.path.join(script_dir, 'nodos_holdco_para_n8n.txt')
extraer_cajas_kmz_a_archivo(archivo_kmz, archivo_salida)
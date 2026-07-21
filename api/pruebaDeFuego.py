import requests
import threading
import time
import random
import string
import json
from typing import List, Dict, Any

# --- CONFIGURACIÓN ---
# URL de tu API pública
API_URL = "http://riscv-api.ac.uma.es/questions/q&a1"
NUM_REQUESTS = 100  # Número de peticiones simultáneas
WITH_HISTORY = True
QUESTION_TYPE = 1

# Lista para almacenar los resultados de cada hilo (petición)
results: List[Dict[str, Any]] = []
# Lock para proteger el acceso a la lista de resultados desde múltiples hilos
results_lock = threading.Lock()

def generate_random_fingerprint(length: int = 32) -> str:
    """Genera una cadena hexadecimal aleatoria para usar como fingerprint."""
    return ''.join(random.choices(string.hexdigits.lower(), k=length))

def worker(thread_id: int):
    """
    Función que ejecuta cada hilo.
    Realiza una petición a la API y registra el resultado.
    """
    fingerprint = generate_random_fingerprint()
    payload = {
        "fingerprint": fingerprint,
        "question_type": QUESTION_TYPE,
        "withHistory": WITH_HISTORY
    }

    start_time = time.monotonic()
    status = "ERROR"
    status_code = -1
    error_message = ""

    try:
        # Realizamos la petición POST con un timeout de 60 segundos
        response = requests.post(API_URL, json=payload, timeout=60)
        status_code = response.status_code
        
        if response.status_code == 200:
            status = "SUCCESS"
        else:
            status = "FAILED"
            error_message = response.text

    except requests.exceptions.RequestException as e:
        status = "EXCEPTION"
        error_message = str(e)

    end_time = time.monotonic()
    latency = end_time - start_time

    # Usamos un lock para añadir el resultado de forma segura a la lista compartida
    with results_lock:
        results.append({
            "thread_id": thread_id,
            "status": status,
            "status_code": status_code,
            "latency_ms": latency * 1000,
            "error": error_message
        })
    if False:
        print(f"Thread {thread_id:3}: Status={status}, Latency={latency*1000:.2f} ms, Code={status_code}")

def main():
    """Función principal que lanza los hilos y muestra los resultados."""
    print(f"🚀 Iniciando prueba de concurrencia con {NUM_REQUESTS} peticiones a {API_URL}...")
    
    threads: List[threading.Thread] = []
    
    overall_start_time = time.monotonic()

    # Crear y lanzar todos los hilos
    for i in range(NUM_REQUESTS):
        thread = threading.Thread(target=worker, args=(i + 1,))
        threads.append(thread)
        thread.start()
        time.sleep(0.005) # Pequeña pausa para no saturar la creación de hilos

    # Esperar a que todos los hilos terminen
    for thread in threads:
        thread.join()

    overall_end_time = time.monotonic()
    total_time = overall_end_time - overall_start_time

    print("\n" + "="*50)
    print("📊 ANÁLISIS DE RESULTADOS")
    print("="*50)

    success_count = sum(1 for r in results if r["status"] == "SUCCESS")
    failed_count = NUM_REQUESTS - success_count
    latencies = [r["latency_ms"] for r in results if r["status"] == "SUCCESS"]

    print(f"Tiempo total de ejecución: {total_time:.2f} segundos")
    print(f"Peticiones exitosas (200 OK): {success_count}")
    print(f"Peticiones fallidas: {failed_count}")

    if latencies:
        avg_latency = sum(latencies) / len(latencies)
        min_latency = min(latencies)
        max_latency = max(latencies)
        rps = success_count / total_time if total_time > 0 else 0

        print(f"\nLatencia (para peticiones exitosas):")
        print(f"  - Promedio: {avg_latency:.2f} ms")
        print(f"  - Mínima:   {min_latency:.2f} ms")
        print(f"  - Máxima:   {max_latency:.2f} ms")
        print(f"\nRendimiento (RPS - Peticiones Por Segundo): {rps:.2f}")

    if failed_count > 0:
        print("\nDetalle de errores:")
        for r in results:
            if r["status"] != "SUCCESS":
                print(f"  - Thread {r['thread_id']}: {r['status']} (Code: {r['status_code']}) - {r['error'][:100]}...")

    print("\n✅ Prueba finalizada.")

if __name__ == "__main__":
    main()

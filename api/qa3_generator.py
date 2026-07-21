"""
Generador de preguntas Q&A3: Codificación binaria a palabras
Convierte un número a parámetros binarios y selecciona animal/planta según reglas.
"""

import json
import struct
from pathlib import Path
from typing import Dict, List


class QA3Generator:
    """
    Genera respuestas codificadas basadas en bits de un número.
    
    Nomenclatura:
    - NUM1: número módulo 256 (8 bits)
    - BIT8: representación binaria de NUM1 (string 8 bits)
    - BIN4: 4 bits menos significativos (string)
    - NUM0: NUM1 módulo 16 (valor de BIN4)
    - E, C, O, S: bit3, bit2, bit1, bit0 respectivamente
    
    Reglas de selección:
    - bit7-bit5: índice fila (0-7)
    - bit4-bit2: índice columna (0-7)
    - bit0 (S): 0=animal, 1=planta
    - bit1 (O): 0=primera letra mayúscula, 1=minúscula
    """
    
    def __init__(self):
        """Carga las palabras desde el archivo JSON"""
        json_path = Path(__file__).parent / "resources" / "palabras.json"
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        self.animales: List[str] = data["animales"]
        self.plantas: List[str] = data["plantas"]
    
    def generate(self, number: int) -> Dict:
        """
        Genera la respuesta Q&A3 a partir de un número.
        
        Args:
            number: Número de entrada
        
        Returns:
            Diccionario con todos los parámetros y la respuesta
        """
        # Cálculos base
        NUM1 = number % 256
        BIT8 = format(NUM1, '08b')
        
        # 4 bits menos significativos
        NUM0 = NUM1 % 16
        BIN4 = format(NUM0, '04b')
        
        # Extraer bits individuales (de menos a más significativo)
        S = int(BIT8[7])  # bit0
        O = int(BIT8[6])  # bit1
        C = int(BIT8[5])  # bit2
        E = int(BIT8[4])  # bit3
        
        # Índices de fila y columna
        fila = int(BIT8[0:3], 2)  # bits 7-5
        columna = int(BIT8[3:6], 2)  # bits 4-2
        
        # Seleccionar lista según bit0 (S)
        word_list = self.plantas if S == 1 else self.animales
        
        # Calcular índice en la lista (fila * 8 + columna)
        idx = fila * 8 + columna
        idx = idx % len(word_list)  # Asegurar que no exceda el tamaño
        
        palabra = word_list[idx]
        
        # Aplicar capitalización según bit1 (O)
        if O == 0:
            palabra = palabra.capitalize()
        
        # Generar secuencia ASCII en hexadecimal
        ascii_hex = ','.join(f"{ord(c):02x}" for c in palabra)
        
        # --- Cálculos adicionales ---
        
        # INT: NUM0 o -NUM0 según O
        INT = NUM0 if O == 0 else -NUM0
        
        # FLOAT: NUM1 o -NUM1 según O
        FLOAT = float(NUM1 if O == 0 else -NUM1)
        
        # IEEE754: Convertir FLOAT a representación IEEE754 de 32 bits
        ieee_bytes = struct.pack('>f', FLOAT)  # Big-endian (más a menos significativo)
        IEEE754 = ','.join(f"{b:02x}" for b in ieee_bytes)
        
        # INT16: Representación de INT en 16 bits
        if C == 0:
            # Complemento a dos (N2)
            if INT >= 0:
                int16_value = INT & 0xFFFF
            else:
                int16_value = (1 << 16) + INT  # Complemento a dos
        else:
            # Complemento a uno (N1)
            if INT >= 0:
                int16_value = INT & 0xFFFF
            else:
                int16_value = (~(-INT) & 0xFFFF)  # Invertir todos los bits
        
        # Convertir a bytes (big-endian: más significativo primero)
        byte_high = (int16_value >> 8) & 0xFF
        byte_low = int16_value & 0xFF
        INT16 = f"{byte_high:02x},{byte_low:02x}"
        
        # INT8: Interpretar NUM1 como entero de 8 bits según C, calcular opuesto
        if C == 0:
            # Complemento a dos
            if NUM1 < 128:
                int8_value = NUM1
            else:
                int8_value = NUM1 - 256
        else:
            # Complemento a uno
            if NUM1 < 128:
                int8_value = NUM1
            elif NUM1 == 255:
                int8_value = 0  # -0 en complemento a uno
            else:
                int8_value = -(~NUM1 & 0xFF)
        
        # Calcular opuesto
        int8_opposite = -int8_value
        
        # Representar en 8 bits según C
        if C == 0:
            # Complemento a dos
            if int8_opposite >= 0:
                int8_byte = int8_opposite & 0xFF
            else:
                int8_byte = (256 + int8_opposite) & 0xFF
        else:
            # Complemento a uno
            if int8_opposite >= 0:
                int8_byte = int8_opposite & 0xFF
            elif int8_opposite == 0:
                int8_byte = 0xFF  # -0 en complemento a uno
            else:
                int8_byte = (~(-int8_opposite) & 0xFF)
        
        INT8 = f"{int8_byte:02x}"
        
        # LITTLE: INT16, IEEE754, INT8, ASCII en little endian
        int16_little = f"{byte_low:02x},{byte_high:02x}"
        ieee_bytes_list = [f"{b:02x}" for b in ieee_bytes]
        ieee_little = ','.join(reversed(ieee_bytes_list))
        LITTLE = f"{int16_little},{ieee_little},{INT8},{ascii_hex}"
        
        # BIG: INT16, IEEE754, INT8, ASCII en big endian
        BIG = f"{INT16},{IEEE754},{INT8},{ascii_hex}"
        
        # ANSWER: Seleccionar según E
        ANSWER = LITTLE if E == 0 else BIG
        
        # DATA_RISCV: LITTLE con alineación (2 bytes cero tras INT16 y 2 al final)
        DATA_RISCV = f"{int16_little},00,00,{ieee_little},{ascii_hex},00,00"
        
        return {
            "palabra": palabra,
            "ascii": ascii_hex,
            "NUM1": NUM1,
            "BIT8": BIT8,
            "BIN4": BIN4,
            "NUM0": NUM0,
            "E": E,
            "C": C,
            "O": O,
            "S": S,
            "INT": INT,
            "FLOAT": FLOAT,
            "IEEE754": IEEE754,
            "INT16": INT16,
            "INT8": INT8,
            "LITTLE": LITTLE,
            "BIG": BIG,
            "RESPUESTA_P1": ANSWER,
            "DATA_RISCV": DATA_RISCV
        }

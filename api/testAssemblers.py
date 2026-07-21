"""
Script de prueba para comparar ensamblador del generador vs DLL
Compara la codificación hexadecimal generada por exam_generator.py
con la producida por el ensamblador C++ (DLL).
"""

import requests
import json
import re
from typing import Dict, List, Tuple


class AssemblerTester:
    """Prueba la consistencia entre generador Python y ensamblador C++"""
    
    def __init__(self, base_url: str = "http://riscv-api.ac.uma.es"):
        self.base_url = base_url
        self.qa2_endpoint = f"{base_url}/questions/q&a2"
        self.assemble_endpoint = f"{base_url}/assemble"
        self.disassemble_endpoint = f"{base_url}/disassemble"
        self.create_session_endpoint = f"{base_url}/session/start"
        self.session_id = None
    
    def create_session(self) -> bool:
        """
        Crea una sesión de simulador
        
        Returns:
            True si se creó la sesión exitosamente
        """
        try:
            response = requests.post(self.create_session_endpoint, timeout=10)
            response.raise_for_status()
            data = response.json()
            self.session_id = data.get('session_id')
            print(f"✅ Sesión creada: {self.session_id}")
            return True
        except requests.exceptions.RequestException as e:
            print(f"❌ Error al crear sesión: {e}")
            return False
    
    def generate_question(self, seed: str, num_instructions: int = 20) -> Dict:
        """
        Genera una pregunta usando el endpoint q&a2
        
        Args:
            seed: Semilla para generación determinista
            num_instructions: Número de instrucciones
        
        Returns:
            Respuesta del servidor con assembly y hex
        """
        payload = {
            "seed": seed,
            "num_instructions": num_instructions
        }
        
        try:
            response = requests.post(self.qa2_endpoint, json=payload, timeout=10)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            print(f"❌ Error al generar pregunta: {e}")
            return None
    
    def assemble_code(self, assembly_code: str) -> List[str]:
        """
        Ensambla código usando el endpoint /assemble (DLL)
        
        Args:
            assembly_code: Código assembly RISC-V
        
        Returns:
            Lista de códigos hexadecimales
        """
        if not self.session_id:
            print("❌ No hay sesión activa. Creando sesión...")
            if not self.create_session():
                return None
        
        payload = {
            "assembly_code": assembly_code
        }
        
        params = {
            "session_id": self.session_id
        }
        
        try:
            response = requests.post(
                self.assemble_endpoint, 
                json=payload, 
                params=params,
                timeout=10
            )
            response.raise_for_status()
            data = response.json()
            
            # El endpoint devuelve machine_code_b64 en base64
            import base64
            machine_code_b64 = data.get('machine_code_b64', '')
            machine_bytes = base64.b64decode(machine_code_b64)
            
            # Convertir bytes a lista de hexadecimales (cada instrucción es 4 bytes)
            hex_codes = []
            for i in range(0, len(machine_bytes), 4):
                word = int.from_bytes(machine_bytes[i:i+4], byteorder='little')
                hex_codes.append(f"0x{word:08X}")
            
            return hex_codes
        except requests.exceptions.RequestException as e:
            print(f"❌ Error al ensamblar código: {e}")
            if hasattr(e.response, 'text'):
                print(f"   Respuesta del servidor: {e.response.text}")
            return None
    
    def disassemble_code(self, hex_codes: List[str]) -> List[str]:
        """
        Desensambla códigos hexadecimales usando el endpoint /disassemble (DLL)
        
        Args:
            hex_codes: Lista de códigos hexadecimales
        
        Returns:
            Lista de instrucciones en assembly
        """
        # Convertir hex codes a bytes
        machine_bytes = bytearray()
        for hex_code in hex_codes:
            hex_clean = hex_code.replace('0x', '').replace('0X', '')
            word = int(hex_clean, 16)
            machine_bytes.extend(word.to_bytes(4, byteorder='little'))
        
        # Codificar a base64
        import base64
        machine_code_b64 = base64.b64encode(machine_bytes).decode('utf-8')
        
        payload = {
            "machine_code_b64": machine_code_b64
        }
        
        try:
            response = requests.post(
                self.disassemble_endpoint, 
                json=payload,
                timeout=10
            )
            response.raise_for_status()
            data = response.json()
            
            # Extraer las instrucciones
            instructions = data.get('instructions', [])
            return [instr.get('instruction', '') for instr in instructions]
        except requests.exceptions.RequestException as e:
            print(f"❌ Error al desensamblar código: {e}")
            if hasattr(e.response, 'text'):
                print(f"   Respuesta del servidor: {e.response.text}")
            return None
    
    def normalize_assembly(self, asm: str) -> str:
        """
        Normaliza una instrucción assembly para comparación
        - Quita espacios extras
        - Convierte 0xN a decimal
        
        Args:
            asm: Instrucción en assembly
        
        Returns:
            Instrucción normalizada
        """
        # Quitar espacios extra y normalizar
        asm = ' '.join(asm.split())
        
        # Convertir 0xN a decimal (ej: 0x10 -> 16)
        def hex_to_dec(match):
            hex_val = match.group(0)
            try:
                dec_val = int(hex_val, 16)
                return str(dec_val)
            except ValueError:
                return hex_val
        
        asm = re.sub(r'0x[0-9A-Fa-f]+', hex_to_dec, asm)
        
        return asm.strip().lower()
    
    def compare_instruction(self, expected: str, actual: str, asm: str, address: str, regenerated_asm: str = '') -> Dict:
        """
        Compara dos códigos hexadecimales
        
        Args:
            expected: Código hex esperado (del generador)
            actual: Código hex real (de la DLL)
            asm: Instrucción en assembly
            address: Dirección de memoria
        
        Returns:
            Diccionario con resultado de comparación
        """
        # Normalizar hexadecimales (quitar 0x y convertir a mayúsculas)
        exp_clean = expected.replace('0x', '').replace('0X', '').upper()
        act_clean = actual.replace('0x', '').replace('0X', '').upper()
        
        hex_match = exp_clean == act_clean
        
        # Comparar assembly normalizado
        asm_normalized = self.normalize_assembly(asm)
        regen_normalized = self.normalize_assembly(regenerated_asm)
        asm_match = asm_normalized == regen_normalized
        
        # Match solo si AMBOS coinciden
        match = hex_match and asm_match
        
        return {
            'match': match,
            'hex_match': hex_match,
            'asm_match': asm_match,
            'address': address,
            'assembly': asm,
            'regenerated_asm': regenerated_asm,
            'asm_normalized': asm_normalized,
            'regen_normalized': regen_normalized,
            'expected': f"0x{exp_clean}",
            'actual': f"0x{act_clean}",
            'difference': None if hex_match else f"Expected {exp_clean} but got {act_clean}",
            'asm_difference': None if asm_match else f"'{asm_normalized}' != '{regen_normalized}'"
        }
    
    def print_comparison_table(self, comparisons: List[Dict]):
        """
        Imprime una tabla comparativa de las instrucciones
        
        Args:
            comparisons: Lista de comparaciones
        """
        print(f"\n{'='*140}")
        print(f"📋 TABLA COMPARATIVA")
        print(f"{'='*140}")
        print(f"{'#':<3} {'Address':<12} {'Assembly':<25} {'Generador':<12} {'DLL':<12} {'Regenerado':<25} {'Hex':<5} {'Asm':<5}")
        print(f"{'-'*140}")
        
        for i, comp in enumerate(comparisons, 1):
            hex_status = '✅' if comp['hex_match'] else '❌'
            asm_status = '✅' if comp['asm_match'] else '❌'
            regen = comp.get('regenerated_asm', '')
            print(f"{i:<3} {comp['address']:<12} {comp['assembly']:<25} {comp['expected']:<12} {comp['actual']:<12} {regen:<25} {hex_status:<5} {asm_status:<5}")
        
        print(f"{'-'*140}")
    
    def run_test(self, seed: str, num_instructions: int = 20) -> Dict:
        """
        Ejecuta un test completo
        
        Args:
            seed: Semilla para el test
            num_instructions: Número de instrucciones
        
        Returns:
            Resultados del test
        """
        print(f"\n{'='*70}")
        print(f"🧪 TEST con seed='{seed}', num_instructions={num_instructions}")
        print(f"{'='*70}")
        
        # Crear sesión si no existe
        if not self.session_id:
            print("\n🔐 Creando sesión...")
            if not self.create_session():
                return {'success': False, 'error': 'No se pudo crear sesión'}
        
        # Paso 1: Generar pregunta
        print("\n📝 Generando pregunta...")
        question = self.generate_question(seed, num_instructions)
        
        if not question:
            return {'success': False, 'error': 'No se pudo generar la pregunta'}
        
        assembly_code = question.get('assembly_code', '')
        expected_hex = question.get('hex_code', [])
        instruction_details = question.get('instruction_details', [])
        
        print(f"✅ Pregunta generada: {len(expected_hex)} instrucciones")
        
        # Paso 2: Ensamblar con DLL
        print("\n🔧 Ensamblando con DLL...")
        actual_hex = self.assemble_code(assembly_code)
        
        if not actual_hex:
            return {'success': False, 'error': 'No se pudo ensamblar con DLL'}
        
        print(f"✅ Código ensamblado: {len(actual_hex)} instrucciones")
        
        # Paso 3: Desensamblar con DLL
        print("\n🔄 Desensamblando con DLL...")
        regenerated_asm = self.disassemble_code(actual_hex)
        
        if not regenerated_asm:
            return {'success': False, 'error': 'No se pudo desensamblar con DLL'}
        
        print(f"✅ Código desensamblado: {len(regenerated_asm)} instrucciones")
        
        # Paso 4: Comparar resultados
        print("\n🔍 Comparando resultados...")
        
        if len(expected_hex) != len(actual_hex):
            print(f"⚠️  ADVERTENCIA: Número de instrucciones diferente")
            print(f"   Generador: {len(expected_hex)}")
            print(f"   DLL:       {len(actual_hex)}")
        
        comparisons = []
        errors = []
        
        for i in range(min(len(expected_hex), len(actual_hex))):
            detail = instruction_details[i] if i < len(instruction_details) else {}
            asm = detail.get('assembly', 'unknown')
            address = detail.get('address', f"0x{0x400000 + i*4:08X}")
            regen_asm = regenerated_asm[i] if i < len(regenerated_asm) else ''
            
            result = self.compare_instruction(
                expected_hex[i],
                actual_hex[i],
                asm,
                address,
                regen_asm
            )
            comparisons.append(result)
            
            if not result['match']:
                errors.append(result)
        
        # Paso 5: Mostrar tabla comparativa
        self.print_comparison_table(comparisons)
        
        # Paso 6: Mostrar resultados
        print(f"\n{'='*70}")
        print(f"📊 RESULTADOS")
        print(f"{'='*70}")
        print(f"Total instrucciones: {len(comparisons)}")
        print(f"✅ Coincidencias totales: {len([c for c in comparisons if c['match']])}")
        print(f"   - Hex coincidentes: {len([c for c in comparisons if c['hex_match']])}")
        print(f"   - Assembly coincidentes: {len([c for c in comparisons if c['asm_match']])}")
        print(f"❌ Errores: {len(errors)}")
        
        if errors:
            print(f"\n{'='*70}")
            print(f"❌ ERRORES ENCONTRADOS ({len(errors)})")
            print(f"{'='*70}")
            
            for i, error in enumerate(errors, 1):
                print(f"\n{i}. {error['address']}: {error['assembly']}")
                if not error['hex_match']:
                    print(f"   [HEX] Generador: {error['expected']}")
                    print(f"   [HEX] DLL:       {error['actual']}")
                    print(f"   [HEX] Diferencia: {error['difference']}")
                if not error['asm_match']:
                    print(f"   [ASM] Original:   '{error['asm_normalized']}'")
                    print(f"   [ASM] Regenerado: '{error['regen_normalized']}'")
                    print(f"   [ASM] Diferencia: {error['asm_difference']}")
        else:
            print("\n✅ ¡Todos los códigos y assembly coinciden perfectamente!")
        
        return {
            'success': True,
            'seed': seed,
            'total': len(comparisons),
            'matches': len([c for c in comparisons if c['match']]),
            'errors': len(errors),
            'comparisons': comparisons,
            'error_details': errors
        }
    
    def run_multiple_tests(self, seeds: List[str], num_instructions: int = 20) -> Dict:
        """
        Ejecuta múltiples tests con diferentes seeds
        
        Args:
            seeds: Lista de semillas para probar
            num_instructions: Número de instrucciones por test
        
        Returns:
            Resumen de todos los tests
        """
        print(f"\n{'='*70}")
        print(f"🚀 EJECUTANDO BATERÍA DE TESTS")
        print(f"{'='*70}")
        print(f"Seeds: {seeds}")
        print(f"Instrucciones por test: {num_instructions}")
        
        results = []
        total_errors = 0
        
        for seed in seeds:
            result = self.run_test(seed, num_instructions)
            if result.get('success'):
                results.append(result)
                total_errors += result.get('errors', 0)
        
        # Resumen final
        print(f"\n{'='*70}")
        print(f"📊 RESUMEN FINAL")
        print(f"{'='*70}")
        print(f"Tests ejecutados: {len(results)}")
        print(f"Total instrucciones probadas: {sum(r['total'] for r in results)}")
        print(f"Total coincidencias: {sum(r['matches'] for r in results)}")
        print(f"Total errores: {total_errors}")
        
        if total_errors == 0:
            print(f"\n🎉 ¡ÉXITO! Todos los tests pasaron sin errores")
        else:
            print(f"\n⚠️  Se encontraron {total_errors} errores en total")
        
        return {
            'total_tests': len(results),
            'total_errors': total_errors,
            'results': results
        }


def main():
    """Función principal de prueba"""
    import random
    numeroTests = 100
    tester = AssemblerTester()
    
    # Generar seeds aleatorios (DNIs de 8 dígitos)
    test_seeds = [str(random.randint(10000000, 99999999)) for _ in range(numeroTests)]
    
    # Ejecutar batería de tests
    summary = tester.run_multiple_tests(test_seeds, num_instructions=12)
    
    # Guardar resultados en JSON
    with open('test_results.json', 'w', encoding='utf-8') as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    
    print(f"\n💾 Resultados guardados en 'test_results.json'")


if __name__ == "__main__":
    main()

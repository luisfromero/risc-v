"""
Generador de ejercicios de examen RISC-V
Genera programas RISC-V deterministas con conjunto reducido de instrucciones,
incluyendo SW/LW para coherencia de memoria e instrucciones exóticas.
"""

"""
TODO: Correcciones Críticas para RISCVExamGenerator
--------------------------------------------------
1. [BIT-SWIZZLING] Corregir encode_instruction para Tipo-B (Branch):
   - El inmediato de 13 bits está fragmentado: imm[12] -> bit 31, imm[11] -> bit 7, 
     imm[10:5] -> bits 30:25, imm[4:1] -> bits 11:8. El bit 0 se ignora.

2. [BIT-SWIZZLING] Corregir encode_instruction para Tipo-J (JAL):
   - Reordenar el inmediato de 21 bits: imm[20] -> bit 31, imm[10:1] -> bits 30:21, 
     imm[11] -> bit 20, imm[19:12] -> bits 19:12.

3. [MÁSCARAS] Asegurar limpieza de bits en LUI/AUIPC:
   - Aplicar (imm & 0xFFFFF) antes del desplazamiento << 12 para evitar que 
     bits de signo o desbordamientos ensucien el opcode o el registro rd.

4. [ALINEACIÓN] Validar inmediatos de salto:
   - Forzar que los offsets en branch y jal sean múltiplos de 2 (o 4 para RV32I) 
     en generate_program para evitar excepciones de alineación en la simulación.

5. [SIMULACIÓN] Robustez de Sign Extension:
   - En simulate_execution, asegurar que las operaciones I-Type (como addi o lw) 
     gestionen el inmediato como signed int de 12 bits de forma consistente con Python.
"""


import random
from typing import Dict, List, Tuple


class RISCVExamGenerator:
    """
    Generador de programas RISC-V para exámenes.
    Produce código ensamblador y hexadecimal con garantías de:
    - Al menos un par SW/LW coherente
    - Instrucciones exóticas (5%)
    - Distribución equilibrada de tipos de instrucción
    """
    
    # Mapeo de registros RISC-V (índice -> nombre ABI)
    REG_MAP = {
        0: 'zero', 1: 'ra', 2: 'sp', 3: 'gp', 4: 'tp',
        5: 't0', 6: 't1', 7: 't2', 8: 's0', 9: 's1',
        10: 'a0', 11: 'a1', 12: 'a2', 13: 'a3', 14: 'a4', 15: 'a5',
        16: 'a6', 17: 'a7', 18: 's2', 19: 's3', 20: 's4', 21: 's5',
        22: 's6', 23: 's7', 24: 's8', 25: 's9', 26: 's10', 27: 's11',
        28: 't3', 29: 't4', 30: 't5', 31: 't6'
    }
    
    # Mapa inverso (nombre ABI -> índice)
    REG_TO_INT = {v: k for k, v in REG_MAP.items()}
    
    # Registros seguros para operaciones (evitamos sp, gp, tp, zero para escritura)
    # Formato numérico: x5-x7 (t0-t2), x28 (t3), x10-x12 (a0-a2), x9, x18 (s1-s2)
    WORK_REGS = ['x5', 'x6', 'x7', 'x28', 'x10', 'x11', 'x12', 'x9', 'x18']
    
    # Conjunto reducido de instrucciones base
    REDUCED_SET = [
        'add', 'sub', 'and', 'or', 'sll',  # R-Type
        'addi', 'ori', 'slti',             # I-Type ALU
        'beq', 'bne',                      # B-Type (Branch)
    ]
    
    # Instrucciones exóticas (5% del total)
    EXOTIC_SET = ['xor', 'sra', 'slt']
    
    # Mapa de opcodes y funciones (basado en especificación RISC-V RV32I)
    OPCODE_MAP = {
        'add':  (0x33, 0x0, 0x00), 'sub':  (0x33, 0x0, 0x20),
        'sll':  (0x33, 0x1, 0x00), 'xor':  (0x33, 0x4, 0x00),
        'or':   (0x33, 0x6, 0x00), 'and':  (0x33, 0x7, 0x00),
        'slt':  (0x33, 0x2, 0x00), 'sra':  (0x33, 0x5, 0x20),
        
        'addi': (0x13, 0x0, None), 'slti': (0x13, 0x2, None),
        'ori':  (0x13, 0x6, None), 
        
        'lw':   (0x03, 0x2, None), 
        'sw':   (0x23, 0x2, None),
        
        'beq':  (0x63, 0x0, None), 'bne':  (0x63, 0x1, None),
        
        'lui':  (0x37, None, None), 'auipc': (0x17, None, None),
        'jal':  (0x6F, None, None)
    }
    
    def __init__(self, seed: str, num_instr: int = 20):
        """
        Inicializa el generador.
        
        Args:
            seed: Semilla para generación determinista (ej: DNI del alumno)
            num_instr: Número total de instrucciones a generar
        """
        self.seed = seed
        self.num_instr = num_instr
        random.seed(seed)
        
        # Estado de memoria y registros (para tracking durante generación)
        self.memory_base = 0x100
        self.memory_state = {}  # {address: value}
        self.register_state = {reg: 0 for reg in range(32)}
        self.hex_data_lw_reg = None  # Registro destino del LW de hex_data
    
    def _get_imm(self, bit_width: int = 12, simplify: bool = True) -> int:
        """
        Genera un inmediato.
        
        Args:
            bit_width: Ancho de bits del inmediato
            simplify: Si True, genera valores pequeños (-10 a 10)
        
        Returns:
            Valor inmediato
        """
        if simplify:
            return random.randint(-10, 10)
        limit = 2**(bit_width - 1) - 1
        return random.randint(-limit, limit)
    
    def _to_bin(self, val: int, n: int) -> int:
        """Convierte valor a binario de n bits (manejo de signo)"""
        return val & ((1 << n) - 1)
    
    def _reg_to_num(self, reg_name: str) -> str:
        """Convierte nombre de registro a formato xNUM"""
        if reg_name.startswith('x'):
            return reg_name
        if reg_name in self.REG_TO_INT:
            return f"x{self.REG_TO_INT[reg_name]}"
        return reg_name
    
    def generate_program(self) -> List[Dict]:
        """
        Genera el programa RISC-V con estructura garantizada.
        
        Returns:
            Lista de diccionarios con información de cada instrucción
        """
        program = [None] * self.num_instr
        
        # --- PASO 1: Estructura Ósea (Memoria y Exóticas) ---
        
        # 1.1 Configurar registro base de memoria (siempre al principio)
        base_reg = 'x8'  # Usamos x8 (s0) como puntero de memoria
        program[0] = {
            'op': 'addi',
            'rd': base_reg,
            'rs1': 'x0',
            'imm': self.memory_base,
            'type': 'I'
        }
        
        # 1.2 Colocar par SW / LW (Coherencia de memoria)
        # SW debe ir antes que LW. Elegimos cuatro índices: init_data, SW, LW, LW_hex_data
        indices = sorted(random.sample(range(1, self.num_instr), 4))
        idx_init, idx_sw, idx_lw, idx_lw_hex = indices[0], indices[1], indices[2], indices[3]
        
        # Usar offsets negativos para evitar conflicto con hex_data (0, 4, 8, C)
        offset_mem = random.choice([-4, -8, -12, -16])
        data_reg = random.choice(self.WORK_REGS)
        data_value = random.randint(10, 100)  # Valor conocido para verificación
        
        # Inicializar registro con valor conocido
        program[idx_init] = {
            'op': 'addi',
            'rd': data_reg,
            'rs1': 'x0',
            'imm': data_value,
            'type': 'I'
        }
        program[idx_sw] = {
            'op': 'sw',
            'src': data_reg,
            'base': base_reg,
            'imm': offset_mem,
            'type': 'S'
        }
        program[idx_lw] = {
            'op': 'lw',
            'dest': data_reg,
            'base': base_reg,
            'imm': offset_mem,
            'type': 'I_mem'
        }
        
        # 1.2b LW de hex_data con offset determinista (0, 4, 8, C según NUM0 % 4)
        try:
            seed_number = int(self.seed)
            NUM0 = seed_number % 16
            offset_hex_data = (NUM0 % 4) * 4  # 0, 4, 8 o 12 (0xC)
        except ValueError:
            offset_hex_data = 0
        
        hex_data_reg = random.choice([r for r in self.WORK_REGS if r != data_reg])
        self.hex_data_lw_reg = hex_data_reg  # Guardar para tracking
        
        program[idx_lw_hex] = {
            'op': 'lw',
            'dest': hex_data_reg,
            'base': base_reg,
            'imm': offset_hex_data,
            'type': 'I_mem'
        }
        
        # 1.3 Insertar instrucción exótica (5% del total, al menos 1)
        num_exotic = max(1, int(self.num_instr * 0.05))
        available_slots = [i for i, x in enumerate(program) if x is None]
        
        for _ in range(num_exotic):
            if not available_slots:
                break
            idx = random.choice(available_slots)
            available_slots.remove(idx)
            op_exotic = random.choice(self.EXOTIC_SET)
            
            rd = random.choice(self.WORK_REGS)
            rs1 = random.choice(self.WORK_REGS)
            # Para slt, xor, sra: evitar rs1 == rs2 cuando sea posible
            if op_exotic in ['slt', 'xor']:
                rs2_candidates = [r for r in self.WORK_REGS if r != rs1]
                rs2 = random.choice(rs2_candidates) if rs2_candidates else random.choice(self.WORK_REGS)
            else:
                rs2 = random.choice(self.WORK_REGS)
            
            program[idx] = {
                'op': op_exotic,
                'rd': rd,
                'rs1': rs1,
                'rs2': rs2,
                'type': 'R'
            }
        
        # --- PASO 2: Relleno Isotrópico ---
        remaining_slots = [i for i, x in enumerate(program) if x is None]
        
        # Bolsa de tipos de instrucciones para el relleno
        deck = []
        deck.extend(['lui'] * 1)     # Al menos un LUI
        deck.extend(['branch'] * 2)  # Dos saltos condicionales
        deck.extend(['jal'] * 1)     # Un salto incondicional
        
        # El resto son ALU
        while len(deck) < len(remaining_slots):
            deck.append('alu')
        
        random.shuffle(deck)
        
        for i, slot_idx in enumerate(remaining_slots):
            task = deck[i]
            instr = {}
            
            if task == 'alu':
                op = random.choice(self.REDUCED_SET)
                # Filtramos los que no son ALU pura
                while op in ['beq', 'bne']:
                    op = random.choice(self.REDUCED_SET)
                
                rd = random.choice(self.WORK_REGS)
                rs1 = random.choice(self.WORK_REGS)
                
                if op in ['add', 'sub', 'and', 'or', 'sll', 'slt', 'xor']:  # R-Type
                    # Para sub y slt: evitar rs1 == rs2 cuando sea posible
                    if op in ['sub', 'slt']:
                        rs2_candidates = [r for r in self.WORK_REGS if r != rs1]
                        rs2 = random.choice(rs2_candidates) if rs2_candidates else random.choice(self.WORK_REGS)
                    else:
                        rs2 = random.choice(self.WORK_REGS)
                    instr = {'op': op, 'rd': rd, 'rs1': rs1, 'rs2': rs2, 'type': 'R'}
                else:  # I-Type (addi, ori, etc)
                    imm = self._get_imm()
                    instr = {'op': op, 'rd': rd, 'rs1': rs1, 'imm': imm, 'type': 'I'}
            
            elif task == 'lui':
                rd = random.choice(self.WORK_REGS)
                imm = random.randint(1, 100)
                instr = {'op': 'lui', 'rd': rd, 'imm': imm, 'type': 'U'}
            
            elif task == 'branch':
                op = random.choice(['beq', 'bne'])
                rs1 = random.choice(self.WORK_REGS)
                # Evitar comparar un registro consigo mismo
                rs2_candidates = [r for r in self.WORK_REGS if r != rs1]
                rs2 = random.choice(rs2_candidates) if rs2_candidates else random.choice(self.WORK_REGS)
                target_offset = random.choice([4, 8, 12])
                instr = {'op': op, 'rs1': rs1, 'rs2': rs2, 'imm': target_offset, 'type': 'B'}
            
            elif task == 'jal':
                rd = 'x0'
                target_offset = random.choice([8, 12])
                instr = {'op': 'jal', 'rd': rd, 'imm': target_offset, 'type': 'J'}
            
            program[slot_idx] = instr
        
        return program
    
    def encode_instruction(self, instr: Dict) -> int:
        """
        Codifica una instrucción a su representación hexadecimal.
        
        Args:
            instr: Diccionario con información de la instrucción
        
        Returns:
            Instrucción codificada como entero de 32 bits
        """
        op_name = instr['op']
        
        try:
            opcode, f3, f7 = self.OPCODE_MAP.get(op_name, (0, 0, 0))
        except ValueError:
            return 0
        
        # Extracción de campos comunes
        # Helper para convertir nombre de registro a índice
        def reg_name_to_int(name):
            if name.startswith('x'):
                return int(name[1:])
            return self.REG_TO_INT.get(name, 0)
        
        # Para I_mem (lw), usar 'dest' en lugar de 'rd'
        rd = reg_name_to_int(instr.get('dest', instr.get('rd', 'x0')))
        rs1 = reg_name_to_int(instr.get('rs1', instr.get('base', 'x0')))
        rs2 = reg_name_to_int(instr.get('rs2', instr.get('src', 'x0')))
        imm = instr.get('imm', 0)
        
        m_code = 0
        
        if instr['type'] == 'R':
            # [funct7] [rs2] [rs1] [funct3] [rd] [opcode]
            m_code = (f7 << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | opcode
        
        elif instr['type'] in ['I', 'I_mem']:
            # [imm 11:0] [rs1] [funct3] [rd] [opcode]
            m_code = (self._to_bin(imm, 12) << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | opcode
        
        elif instr['type'] == 'S':
            # [imm 11:5] [rs2] [rs1] [funct3] [imm 4:0] [opcode]
            imm_bin = self._to_bin(imm, 12)
            imm_11_5 = (imm_bin >> 5) & 0x7F
            imm_4_0 = imm_bin & 0x1F
            m_code = (imm_11_5 << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | (imm_4_0 << 7) | opcode
        
        elif instr['type'] == 'B':
            # [imm 12] [imm 10:5] [rs2] [rs1] [funct3] [imm 4:1] [imm 11] [opcode]
            b_imm = self._to_bin(imm, 13)
            bit_12 = (b_imm >> 12) & 1
            bit_11 = (b_imm >> 11) & 1
            bit_10_5 = (b_imm >> 5) & 0x3F
            bit_4_1 = (b_imm >> 1) & 0xF
            m_code = ((bit_12 << 31) | (bit_10_5 << 25) | (rs2 << 20) | 
                     (rs1 << 15) | (f3 << 12) | (bit_4_1 << 8) | (bit_11 << 7) | opcode)
        
        elif instr['type'] == 'U':
            # [imm 31:12] [rd] [opcode]
            # m_code = ( self._to_bin(imm, 20)            << 12) | (rd << 7) | opcode
            m_code = ((self._to_bin(imm, 20) & 0xFFFFF) << 12) | (rd << 7) | opcode
            m_code = ((imm & 0xFFFFF) << 12) | (rd << 7) | opcode
        elif instr['type'] == 'J':
            # [imm 20] [imm 10:1] [imm 11] [imm 19:12] [rd] [opcode]
            j_imm = self._to_bin(imm, 21)
            bit_20 = (j_imm >> 20) & 1
            bit_19_12 = (j_imm >> 12) & 0xFF
            bit_11 = (j_imm >> 11) & 1
            bit_10_1 = (j_imm >> 1) & 0x3FF
            m_code = ((bit_20 << 31) | (bit_10_1 << 21) | (bit_11 << 20) | 
                     (bit_19_12 << 12) | (rd << 7) | opcode)
        
        return m_code
    
    def instruction_to_asm(self, instr: Dict) -> str:
        """
        Convierte una instrucción a su representación en ensamblador.
        
        Args:
            instr: Diccionario con información de la instrucción
        
        Returns:
            String con la instrucción en ensamblador
        """
        if instr['type'] == 'R':
            return f"{instr['op']} {instr['rd']}, {instr['rs1']}, {instr['rs2']}"
        elif instr['type'] == 'I':
            return f"{instr['op']} {instr['rd']}, {instr['rs1']}, {instr['imm']}"
        elif instr['type'] == 'I_mem':
            return f"{instr['op']} {instr['dest']}, {instr['imm']}({instr['base']})"
        elif instr['type'] == 'S':
            return f"{instr['op']} {instr['src']}, {instr['imm']}({instr['base']})"
        elif instr['type'] == 'B':
            return f"{instr['op']} {instr['rs1']}, {instr['rs2']}, {instr['imm']}"
        elif instr['type'] == 'U':
            return f"{instr['op']} {instr['rd']}, {instr['imm']}"
        elif instr['type'] == 'J':
            return f"{instr['op']} {instr['rd']}, {instr['imm']}"
        return "unknown"
    
    def simulate_execution(self, program: List[Dict], initial_memory: Dict[int, int] = None) -> Tuple[Dict[int, int], Dict[int, int]]:
        """
        Simula la ejecución del programa (simulación simplificada).
        Retorna el estado final de registros y memoria.
        
        Args:
            program: Lista de instrucciones
            initial_memory: Memoria pre-cargada (opcional)
        
        Returns:
            Tupla (registros_finales, memoria_final)
        """
        # Helper para convertir nombre de registro a índice
        def reg_to_int(name):
            if name.startswith('x'):
                return int(name[1:])
            return self.REG_TO_INT.get(name, 0)
        
        registers = {i: 0 for i in range(32)}
        memory = initial_memory.copy() if initial_memory else {}
        pc = 0x400000
        
        for instr in program:
            op = instr['op']
            
            # Simulación simplificada (solo algunas operaciones básicas)
            if instr['type'] == 'I' and op == 'addi':
                rd = reg_to_int(instr['rd'])
                rs1 = reg_to_int(instr['rs1'])
                if rd != 0:  # No escribir en x0
                    # Manejar inmediatos con signo correctamente
                    imm_signed = instr['imm']
                    registers[rd] = (registers[rs1] + imm_signed) & 0xFFFFFFFF
            
            elif instr['type'] == 'I' and op == 'ori':
                rd = reg_to_int(instr['rd'])
                rs1 = reg_to_int(instr['rs1'])
                if rd != 0:
                    # Convertir inmediato a 12 bits sin signo, luego extender con signo a 32 bits
                    imm_12bit = instr['imm'] & 0xFFF
                    # Extender signo de 12 a 32 bits
                    if imm_12bit & 0x800:  # bit 11 es 1 (negativo)
                        imm_extended = imm_12bit | 0xFFFFF000
                    else:
                        imm_extended = imm_12bit
                    registers[rd] = (registers[rs1] | imm_extended) & 0xFFFFFFFF
            
            elif instr['type'] == 'I' and op == 'slti':
                rd = reg_to_int(instr['rd'])
                rs1 = reg_to_int(instr['rs1'])
                if rd != 0:
                    val1 = registers[rs1]
                    val2 = instr['imm']
                    # Convertir a signed
                    if val1 & 0x80000000:
                        val1 = val1 - 0x100000000
                    registers[rd] = 1 if val1 < val2 else 0
            
            elif instr['type'] == 'R':
                rd = reg_to_int(instr['rd'])
                rs1 = reg_to_int(instr['rs1'])
                rs2 = reg_to_int(instr['rs2'])
                
                if rd != 0:
                    if op == 'add':
                        registers[rd] = (registers[rs1] + registers[rs2]) & 0xFFFFFFFF
                    elif op == 'sub':
                        registers[rd] = (registers[rs1] - registers[rs2]) & 0xFFFFFFFF
                    elif op == 'and':
                        registers[rd] = registers[rs1] & registers[rs2]
                    elif op == 'or':
                        registers[rd] = registers[rs1] | registers[rs2]
                    elif op == 'xor':
                        registers[rd] = registers[rs1] ^ registers[rs2]
                    elif op == 'sll':
                        # Desplazamiento lógico a la izquierda (toma 5 bits inferiores de rs2)
                        shift_amount = registers[rs2] & 0x1F
                        registers[rd] = (registers[rs1] << shift_amount) & 0xFFFFFFFF
                    elif op == 'sra':
                        # Desplazamiento aritmético a la derecha (mantiene signo)
                        shift_amount = registers[rs2] & 0x1F
                        val = registers[rs1]
                        # Convertir a signed int32 para el desplazamiento aritmético
                        if val & 0x80000000:  # Si es negativo
                            val = val - 0x100000000
                        registers[rd] = (val >> shift_amount) & 0xFFFFFFFF
                    elif op == 'slt':
                        # Set less than (signed)
                        val1 = registers[rs1]
                        val2 = registers[rs2]
                        # Convertir a signed
                        if val1 & 0x80000000:
                            val1 = val1 - 0x100000000
                        if val2 & 0x80000000:
                            val2 = val2 - 0x100000000
                        registers[rd] = 1 if val1 < val2 else 0
            
            elif instr['type'] == 'S' and op == 'sw':
                base = reg_to_int(instr['base'])
                src = reg_to_int(instr['src'])
                # El offset es con signo, Python maneja correctamente sumas con negativos
                offset = instr['imm']
                # Calcular dirección (puede desbordarse, por eso enmascaramos)
                addr = (registers[base] + offset) & 0xFFFFFFFF
                memory[addr] = registers[src] & 0xFFFFFFFF
            
            elif instr['type'] == 'I_mem' and op == 'lw':
                base = reg_to_int(instr['base'])
                dest = reg_to_int(instr['dest'])
                # El offset es con signo
                offset = instr['imm']
                addr = (registers[base] + offset) & 0xFFFFFFFF
                if dest != 0:
                    registers[dest] = memory.get(addr, 0) & 0xFFFFFFFF
            
            elif instr['type'] == 'U' and op == 'lui':
                rd = reg_to_int(instr['rd'])
                if rd != 0:
                    registers[rd] = (instr['imm'] << 12) & 0xFFFFFFFF
            
            pc += 4
        
        return registers, memory
    
    def generate_full_exam(self) -> Dict:
        """
        Genera un ejercicio completo de examen con toda la información necesaria.
        
        Returns:
            Diccionario con código assembly, hexadecimal, y estados esperados
        """
        program = self.generate_program()
        
        # Generar código assembly
        assembly_lines = []
        for instr in program:
            assembly_lines.append(self.instruction_to_asm(instr))
        assembly_code = '\n'.join(assembly_lines)
        
        # Generar código hexadecimal
        hex_codes = []
        for instr in program:
            encoded = self.encode_instruction(instr)
            hex_codes.append(f"0x{encoded:08X}")
        
        # Generar hex_data usando QA3Generator con la seed como número
        from qa3_generator import QA3Generator
        try:
            seed_number = int(self.seed)
            qa3_gen = QA3Generator()
            qa3_result = qa3_gen.generate(seed_number)
            hex_data = qa3_result['DATA_RISCV']
            hex_data_bytes = [int(b, 16) for b in hex_data.split(',')]
        except (ValueError, KeyError):
            # Si la seed no es numérica o falla la generación, usar datos por defecto
            hex_data = "00,00,00,00,00,00,00,00,00,00,00,00,00,00,00,00"
            hex_data_bytes = [0] * 16
        
        # Pre-cargar hex_data en memoria antes de simular
        initial_memory = {}
        for i in range(0, 16, 4):
            addr = self.memory_base + i
            # Combinar 4 bytes en little-endian a palabra de 32 bits
            word = (hex_data_bytes[i] | 
                   (hex_data_bytes[i+1] << 8) | 
                   (hex_data_bytes[i+2] << 16) | 
                   (hex_data_bytes[i+3] << 24))
            initial_memory[addr] = word
        
        # Simular ejecución con hex_data pre-cargado
        final_registers, final_memory = self.simulate_execution(program, initial_memory)
        
        # Convertir registros a formato legible
        def reg_to_int(name):
            if name.startswith('x'):
                return int(name[1:])
            return self.REG_TO_INT.get(name, 0)
        
        registers_readable = {}
        for idx, value in final_registers.items():
            # Incluir siempre el registro del LW de hex_data aunque sea 0
            hex_data_reg_idx = reg_to_int(self.hex_data_lw_reg) if self.hex_data_lw_reg else -1
            if value != 0 or idx == hex_data_reg_idx:
                reg_name = f"x{idx} ({self.REG_MAP[idx]})"
                registers_readable[reg_name] = {
                    'decimal': value,
                    'hex': f"0x{value:08X}",
                    'binary': f"{value:032b}"
                }
        
        # Convertir memoria a formato legible
        memory_readable = {}
        for addr, value in final_memory.items():
            memory_readable[f"0x{addr:08X}"] = {
                'decimal': value,
                'hex': f"0x{value:08X}"
            }
        
        return {
            'seed': self.seed,
            'num_instructions': self.num_instr,
            'assembly_code': assembly_code,
            'hex_code': hex_codes,
            'hex_data': hex_data,
            'initial_pc': '0x00400000',
            'final_state': {
                'registers': registers_readable,
                'memory': memory_readable
            },
            'instruction_details': [
                {
                    'address': f"0x{0x400000 + i*4:08X}",
                    'hex': hex_codes[i],
                    'assembly': self.instruction_to_asm(program[i]),
                    'type': program[i]['type']
                }
                for i in range(len(program))
            ]
        }


def generate_exam_question(seed: str, num_instr: int = 20) -> Dict:
    """
    Función helper para generar un ejercicio de examen.
    
    Args:
        seed: Semilla (ej: DNI del alumno)
        num_instr: Número de instrucciones
    
    Returns:
        Diccionario con el ejercicio completo
    """
    generator = RISCVExamGenerator(seed=seed, num_instr=num_instr)
    return generator.generate_full_exam()

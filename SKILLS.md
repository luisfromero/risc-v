# SKILLS.md - Guía de Desarrollo del Proyecto RISC-V Simulator

## Stack Tecnológico

### Backend
- **FastAPI** (Python): API REST para simulación y generación de ejercicios
- **C++ Core**: Motor de simulación RISC-V (compilado con CMake)
- **ctypes**: Binding entre Python y biblioteca C++
- **Uvicorn**: Servidor ASGI (puerto 8070)

### Frontend
- **Flutter/Dart**: Interfaz de usuario del simulador

### Build System
- **CMake**: Compilación del núcleo C++
- **Visual Studio**: Generador por defecto en Windows

## Estructura del Proyecto

```
riscv/
├── api/                           # Backend FastAPI
│   ├── main.py                    # Endpoints principales
│   ├── exam_generator.py          # Generador Q&A2 (exámenes RISC-V)
│   ├── qa3_generator.py           # Generador Q&A3 (codificación binaria)
│   ├── generator.py               # Utilidades de generación
│   ├── control_table_data.py      # Tabla de control del procesador
│   ├── program_data.py            # Programas predefinidos
│   └── resources/
│       ├── palabras.json          # Animales y plantas (6 caracteres)
│       └── instructions.json      # Especificación RISC-V
├── core/                          # Núcleo C++ del simulador
│   ├── src/                       # Implementación
│   └── include/                   # Headers
├── build/                         # Salida de CMake (ignorado en git)
├── simulator_ui/                  # Frontend Flutter
├── programs/                      # Ensamblador y programas .asm
└── tests/                         # Tests del simulador
```

## Convenciones de Código

### Python/FastAPI
- **Pydantic Models**: Para validación de entrada
- **Documentación**: Docstrings detallados con ejemplos
- **Nomenclatura**: snake_case para funciones/variables
- **Importaciones**: Módulos locales al inicio de funciones cuando sea necesario

### Generación de Exámenes

#### Q&A2 - Ejercicios RISC-V
- **Archivo**: `exam_generator.py`
- **Clase**: `RISCVExamGenerator`
- **Semilla**: Solo números (ej: DNI del alumno)
- **Default**: 12 instrucciones (configurable 5-50)
- **Garantías**:
  - Inicialización de registro base (`s0`) con dirección de memoria
  - Inicialización de registro de datos con valor conocido
  - Par SW/LW coherente (guardar y cargar mismo valor)
  - Instrucciones exóticas (~5%): xor, sra, slt
  - Distribución equilibrada: ALU, branches, jumps

#### Q&A3 - Codificación Binaria
- **Archivo**: `qa3_generator.py`
- **Clase**: `QA3Generator`
- **Entrada**: Número entero (ej: DNI)
- **Cálculos**:
  - `NUM0 = number % 16` (4 bits)
  - `NUM1 = number % 256` (8 bits)
  - `BIN4 = NUM0 en binario` → bits E, C, O, S
  - `BIT8 = NUM1 en binario`

**Bits de control:**
- `E` (bit3): Endianness (0=little, 1=big)
- `C` (bit2): Complemento (0=C2, 1=C1)
- `O` (bit1): Opuesto (0=mismo, 1=negativo)
- `S` (bit0): Sustantivo (0=animal, 1=planta)

**Salidas generadas:**
- `INT`: NUM0 con signo según O
- `FLOAT`: NUM1 como float según O
- `IEEE754`: Representación IEEE-754 (32 bits, hex)
- `INT16`: INT en 16 bits según C (C2 o C1)
- `INT8`: Opuesto de NUM1 interpretado como signado según C
- `LITTLE`: INT16 + IEEE754 + INT8 + ASCII (little-endian)
- `BIG`: INT16 + IEEE754 + INT8 + ASCII (big-endian)
- `ANSWER`: LITTLE si E==0, BIG si E==1
- `RISCV`: LITTLE con padding para alineación (2 bytes tras INT16 y al final)
- `palabra`: Animal/planta de 6 caracteres según tabla
- `ascii`: Código ASCII de palabra en hex

### Formato de Respuestas
- **Hexadecimal**: Sin prefijos (`0x`), sin sufijos, minúsculas
- **Separadores**: Comas sin espacios (`aa,bb,cc`)
- **Capitalización**: Primera letra mayúscula si O==0

## Tasks Disponibles

```bash
# Limpiar build
"Clean Project"

# Configurar CMake
"Configure C++ Core (CMake)"

# Compilar C++
"Compile C++ Core"

# Gestión FastAPI
"Start FastAPI Server"      # Puerto 8070
"Stop Uvicorn"

# Pipeline completo
"API: Detener, Compilar y Reiniciar"  # Task por defecto
```

## Rutas API Principales

### Simulación
- `POST /session/start` - Iniciar sesión
- `GET /state` - Estado del simulador
- `POST /reset` - Reiniciar
- `POST /step` - Ejecutar ciclo
- `POST /step_back` - Retroceder ciclo
- `POST /run` - Ejecutar hasta breakpoint
- `GET /memory/data` - Memoria de datos
- `GET /memory/instructions` - Memoria de instrucciones
- `POST /assemble` - Ensamblar código RISC-V

### Generación de Exámenes
- `POST /questions/q&a2` - Ejercicio RISC-V completo
  - Entrada: `{"seed": "12345678", "num_instructions": 12}`
  - Genera: assembly, hex, estados finales

- `GET /questions/q&a3` - Codificación binaria
  - Entrada: `?number=<DNI>`
  - Genera: todos los formatos de representación

## Datos de Referencia

### palabras.json
- 64 animales de 6 caracteres
- 64 plantas de 6 caracteres
- Indexación: fila (bits 7-5) × 8 + columna (bits 4-2)

### Conjunto RISC-V Reducido
**Base**: add, sub, and, or, sll, addi, ori, slti, beq, bne, lw, sw, lui, jal
**Exóticas**: xor, sra, slt

### Registros de Trabajo
`t0, t1, t2, t3, a0, a1, a2, s0, s1, s2`

## Buenas Prácticas

1. **Siempre inicializar registros** antes de usarlos en SW
2. **Validar entrada numérica** en generadores de examen
3. **Usar alineación** para datos en memoria RISC-V (múltiplos de 4)
4. **Documentar cambios** en algoritmos de generación
5. **Verificar** que palabras.json tenga exactamente 6 caracteres por palabra
6. **Mantener determinismo** en generación con seeds numéricas

## Debugging

### Compilación C++
```bash
cmake -S . -B build
cmake --build build
```

### FastAPI
```bash
cd api
python -m uvicorn main:app --host 0.0.0.0 --port 8070 --reload
```

### Verificar DLL
Buscar en: `build/Debug/simulator.dll` o `build/Release/simulator.dll`

---

**Última actualización**: Marzo 2026  
**Mantenedor**: Profesor - Arquitectura de Computadores

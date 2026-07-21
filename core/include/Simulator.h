#include "Config.h"
#include "Memory.h"
#include "RegisterFile.h"
#include "Cache.h"
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string>
#include <fstream>
#include <vector>
#include "Mux.h"
#include "Adder.h"
#include "ALU.h"
#include "SignExtender.h"
#include "ControlUnit.h"
#include "CoreTypes.h"
#include "CoreExport.h"
#include "Assembler.h"

// Estructura para guardar una "instantánea" del estado del simulador.
struct StateSnapshot {
    uint32_t pc;
    RegisterFile register_file; // Copia completa del banco de registros
    DatapathState datapath;     // Copia completa del estado del datapath
    uint32_t current_cycle;
    std::string instructionString;
    Memory d_mem;               // Copia de la memoria de datos

    // Constructor explícito para inicializar todos los miembros.
    // Necesario porque Memory no tiene un constructor por defecto.
    StateSnapshot(uint32_t p, const RegisterFile& rf, const DatapathState& dp, uint32_t cc, const std::string& is, const Memory& dm)
        : pc(p), register_file(rf), datapath(dp), current_cycle(cc), instructionString(is), d_mem(dm) {}

    // Constructor por defecto para que std::vector pueda manejarlo.
    // Inicializamos d_mem con un tamaño por defecto (256, como en el simulador).
    StateSnapshot() : d_mem(DMEM_SIZE) {}
};

static const char* const GPR_NAMES[32] = {
    "zero", "ra", "sp", "gp", "tp", "t0", "t1", "t2",
    "s0", "s1", "a0", "a1", "a2", "a3", "a4", "a5",
    "a6", "a7", "s2", "s3", "s4", "s5", "s6", "s7",
    "s8", "s9", "s10", "s11", "t3", "t4", "t5", "t6"
};

class SIMULATOR_API Simulator {
public:
    // El constructor ahora acepta un modelo de pipeline.
    Simulator(size_t mem_size, PipelineModel model = PipelineModel::SingleCycle);
    RISCVAssembler assembler;

    // Carga un programa en la memoria.
    void load_program(const std::vector<uint8_t>& program, PipelineModel model = PipelineModel::SingleCycle );
    void load_program(const char* assembly_code, PipelineModel model = PipelineModel::SingleCycle);
    std::vector<uint8_t> assemble(const char* assembly_code);

    // Ejecuta un solo ciclo de instrucción.
    void step();

    // Configura las opciones de gestión de riesgos.
    void set_hazard_options(bool stalls, bool flushes, bool forwarding);

    // Configura los retardos de propagación de los componentes.
    void set_delays(uint32_t pc, uint32_t z_and, uint32_t adders,
                    uint32_t muxes, uint32_t alu, uint32_t control,
                    uint32_t memory, uint32_t regs, uint32_t reg_wr,
                    uint32_t imm_ext);

    // Retrocede un ciclo en la simulación.
    void step_back();

    // Ejecuta la simulación hasta que se cumpla una condición (breakpoint, bucle, etc.).
    int stepsUntil(const std::vector<uint32_t>& breakpoints);

    int stepsUntilN(int n);

    void reset(PipelineModel model = PipelineModel::SingleCycle, uint32_t _initial_pc=0);
    
    // Devuelve el estado actual para la API.
    uint32_t get_pc() const;
    uint32_t get_status_register() const;
    DatapathState get_datapath_state() const;
    std::string get_instruction_string() const;
    const char* get_history_as_json();
 
    const RegisterFile& get_registers() const;

    // Devuelve el contenido de la memoria de datos (para modo didáctico).
    const std::vector<uint8_t>& get_d_mem() const;
    std::vector<std::pair<uint32_t, std::string>> get_i_mem()  ;
private:
    uint32_t initial_pc; // Program Counter
    uint32_t pc; // Program Counter
    uint32_t pc_delay=DELAY_PC; 
    uint32_t delay_z_and=DELAY_Z_AND;
    uint32_t criticalTime=0;
    uint32_t status_reg;
    DatapathState datapath;   // Estado actual del datapath (todas las señales con valor + ready_at)
    uint32_t current_cycle;   // Ciclo actual de simulación (tiempo absoluto tipo reloj de pared)
    std::ofstream m_logfile;  // Fichero para el log
    RegisterFile register_file;
    PipelineModel model;

    // --- Opciones de gestión de riesgos ---
    bool handle_load_use_hazard;
    bool handle_branch_flush;
    bool handle_forwarding;

    // Componentes para el modo General (con cachés)
    Memory memory; // Memoria principal unificada
    InstructionCache i_cache;
    DataCache d_cache;

    // Componentes para el modo SingleCycle (didáctico)
    Memory i_mem; // Memoria de instrucciones de 256 bytes
    Memory d_mem; // Memoria de datos de 256 bytes

    // --- Unidades funcionales ---
    Mux2 mux_PC;
    Mux2 mux_B;
    Mux4 mux_C;
    SignExtender sign_extender;
    Adder adder;
    ALU alu;
    Adder4 adder4;
    ControlUnit control_unit;

    int total_micro_cycles=5;
    






    // Funciones privadas para el ciclo
    uint32_t fetch();
    void decode_and_execute(uint32_t instruction);
    void simulate_single_cycle(uint32_t instruction);
    void simulate_multi_cycle(uint32_t instruction);
    void simulate_pipeline(uint32_t instruction);

    std::string disassemble(uint32_t instruction, const InstructionInfo* info) const;
    std::string instructionString ="nop";

    // --- Historial para rebobinado ---
    std::vector<StateSnapshot> history;
    size_t history_pointer;

    // --- Tabla de decodificación ---
    // La estructura y la tabla se mueven dentro de la clase para que tengan
    // acceso a los miembros privados.
    struct InstructionFormat {
        uint32_t mask;
        uint32_t match;
        void (Simulator::*execute)(uint32_t);
    };

};

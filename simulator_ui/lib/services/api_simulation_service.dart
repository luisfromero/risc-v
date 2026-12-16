// simulator_ui/lib/services/api_simulation_service.dart

import 'dart:async';
import 'dart:convert';
import 'package:http/http.dart' as http;
import '../simulation_mode.dart';
import '../datapath_state.dart';
import 'simulation_service.dart';
import 'dart:typed_data';

class ApiSimulationService implements SimulationService {

  // Servidores de la API, en orden de preferencia. Se fijan al compilar:
  //   flutter build web --dart-define=API_URL=... --dart-define=API_FALLBACK_URL=...
  // API_FALLBACK_URL vacío = sin respaldo. Ver replica/README.md.
  static const String _primaryUrl =
      String.fromEnvironment('API_URL', defaultValue: 'http://riscv-api.ac.uma.es');
  static const String _fallbackUrl =
      String.fromEnvironment('API_FALLBACK_URL', defaultValue: 'https://vereda.uma.es/riscv-api');

  static const Duration _probeTimeout = Duration(seconds: 5);
  static const Duration _requestTimeout = Duration(seconds: 30);

  // Servidor en uso. La sesión vive en ese servidor, así que solo se cambia
  // al abrir una sesión nueva (initialize / _recover).
  String _baseUrl = _primaryUrl;
  String? _sessionId;
  SimulationMode _currentMode = SimulationMode.singleCycle;
  // Para mantener el estado actual, incluyendo las memorias que se cargan bajo demanda.
  SimulationState? _currentState;
  // Último cuerpo enviado a /reset, para reconstruir la sesión si se pierde.
  Map<String, dynamic>? _lastResetBody;

  List<String> get _candidates =>
      {_primaryUrl, _fallbackUrl}.where((u) => u.isNotEmpty).toList();

  @override
  Future<void> initialize() async {
    // Abre una sesión en el primer servidor que responda.
    Object? lastError;
    for (final url in _candidates) {
      try {
        final response = await http
            .post(Uri.parse('$url/session/start'))
            .timeout(_probeTimeout);
        if (response.statusCode == 200) {
          _baseUrl = url;
          _sessionId = jsonDecode(response.body)['session_id'];
          // ignore: avoid_print
          print('Nueva sesión de API iniciada en $url: $_sessionId');
          return;
        }
        lastError = 'HTTP ${response.statusCode}';
      } catch (e) {
        lastError = e;
      }
      // ignore: avoid_print
      print('API no disponible en $url ($lastError)');
    }
    throw Exception('Failed to start a new session on any API server: $lastError');
  }

  // Errores que indican que la sesión o el servidor se han perdido:
  // 404 = sesión caducada o servidor reiniciado; 502/503/504 = API caída tras el proxy.
  static bool _needsRecovery(int status) =>
      status == 404 || status == 502 || status == 503 || status == 504;

  // Abre una sesión nueva (en el primer servidor disponible) y repite el último
  // reset, de modo que el usuario recupera su programa (vuelve a empezar).
  Future<void> _recover() async {
    // ignore: avoid_print
    print('Sesión perdida en $_baseUrl; abriendo una nueva...');
    await initialize();
    if (_lastResetBody != null) {
      final uri = Uri.parse('$_baseUrl/reset')
          .replace(queryParameters: {'session_id': _sessionId!});
      await http
          .post(uri,
              headers: {'Content-Type': 'application/json'},
              body: jsonEncode(_lastResetBody))
          .timeout(_requestTimeout);
    }
  }

  // Envía una petición asociada a la sesión. Si la sesión o el servidor se han
  // perdido, recupera la sesión (quizá en el servidor de respaldo) y reintenta una vez.
  Future<http.Response> _send(String method, String path,
      {Map<String, dynamic>? json}) async {
    Future<http.Response> once() {
      final uri = Uri.parse('$_baseUrl$path')
          .replace(queryParameters: {'session_id': _sessionId!});
      final Future<http.Response> f;
      if (method == 'GET') {
        f = http.get(uri);
      } else if (json != null) {
        f = http.post(uri,
            headers: {'Content-Type': 'application/json'}, body: jsonEncode(json));
      } else {
        f = http.post(uri);
      }
      return f.timeout(_requestTimeout);
    }

    try {
      final response = await once();
      if (!_needsRecovery(response.statusCode)) return response;
    } on http.ClientException {
      // Servidor inaccesible: se intenta recuperar.
    } on TimeoutException {
      // Servidor colgado: se intenta recuperar.
    }
    await _recover();
    return once();
  }

  // Helper para asegurarse de que la sesión está inicializada.
  void _checkSession() {
    if (_sessionId == null) {
      throw Exception('El servicio de simulación no ha sido inicializado. Llama a initialize() primero.');
    }
  }

  @override
  Future<SimulationState> step() async {
    if (_currentState == null) {
      throw Exception(
          "El estado del simulador no está inicializado. Llama a reset() primero.");
    }
    _checkSession();

    // Guardamos el estado anterior antes de cualquier llamada asíncrona.
    final stateBeforeStep = _currentState!;

    final response = await _send('POST', '/step');
    if (response.statusCode != 200) {
      // ignore: avoid_print
      print('Error en la API /step: ${response.statusCode}\n${response.body}');
      throw Exception('Failed to call step API: ${response.statusCode}');
    }

    // Este es el nuevo estado con registros, PC, etc. actualizados, pero memorias vacías/antiguas.
    final newStateFromStep =
        SimulationState.fromJson(jsonDecode(utf8.decode(response.bodyBytes)));

    // Comprobamos si la instrucción ejecutada requiere actualizar la memoria de datos.
    bool needMemoryUpdate = false;
    if (_currentMode == SimulationMode.pipeline) {
      needMemoryUpdate = newStateFromStep.busValues["Pipe_MemWr"] == 1;
    } else {
      needMemoryUpdate = newStateFromStep.busValues["control_MemWr"] == 1;
    }

    // Si es necesario, obtenemos la nueva memoria de datos.
    final dataMemory = needMemoryUpdate
        ? (await getDataMemory()).dataMemory
        : stateBeforeStep.dataMemory;

    // Combinamos el nuevo estado de los registros con las memorias correctas.
    _currentState = newStateFromStep.copyWith(
      instructionMemory: stateBeforeStep.instructionMemory,
      dataMemory: dataMemory,
    );

    return _currentState!;
  }

 // api_simulation_service.dart

@override
Future<SimulationState> getDataMemory() async {
  _checkSession();
  if (_currentState == null) {
    throw Exception(
        "El estado del simulador no está inicializado. Llama a reset() primero.");
  }

  final response = await _send('GET', '/memory/data');
      
  if (response.statusCode == 200) {
    // CORRECTO: Tomamos los bytes directamente de la respuesta.
    final Uint8List dataMemory = response.bodyBytes;
    
    _currentState = _currentState!.copyWith(dataMemory: dataMemory);
    return _currentState!;
  } else {
    // ignore: avoid_print
    print(
        'Error en la API /memory/data: ${response.statusCode}\n${response.body}');
    throw Exception('Failed to call getDataMemory API: ${response.statusCode}');
  }
}
 
  @override
  Future<SimulationState> getInstructionMemory() async
  {
    _checkSession();
    if (_currentState == null) {
      throw Exception(
          "El estado del simulador no está inicializado. Llama a reset() primero.");
    }
    final response = await _send('GET', '/memory/instructions');
    if (response.statusCode == 200) {
      final instructionMemoryList =
          jsonDecode(utf8.decode(response.bodyBytes)) as List;
      final instructionMemory = instructionMemoryList
          .map((item) =>
              InstructionMemoryItem.fromJson(item as Map<String, dynamic>))
          .toList();

      _currentState =
          _currentState!.copyWith(instructionMemory: instructionMemory);
          
      return _currentState!;
    } else {
      // ignore: avoid_print
      print(
          'Error en la API /memory/instructions: ${response.statusCode}\n${response.body}');
      throw Exception(
          'Failed to call getInstructionMemory API: ${response.statusCode}');
    }
    
  }

  @override
  Future<SimulationState> stepBack() async {
    _checkSession();
    final response = await _send('POST', '/step_back');
    if (response.statusCode == 200) {
      final newState =
          SimulationState.fromJson(jsonDecode(utf8.decode(response.bodyBytes)));
      _currentState = newState.copyWith(
        instructionMemory: _currentState?.instructionMemory,
        dataMemory: _currentState?.dataMemory,
      );
      return _currentState!;
    } else {
      // ignore: avoid_print
      print(
          'Error en la API /step_back: ${response.statusCode}\n${response.body}');
      throw Exception('Failed to call step_back API: ${response.statusCode}');
    }
  }

  @override
  Future<SimulationState> reset({
    required SimulationMode mode,
    int initial_pc = 0,
    String? assemblyCode,
    Uint8List? binCode,
    bool hazardsEnabled = true, // Añadimos el parámetro
  }) async {
    _checkSession();
    _currentMode = mode; // Guardamos el modo actual para usarlo en step()
    // Mapea el enum de Dart al string que espera la API de Python.
    const modelMap = {
      SimulationMode.singleCycle: 'SingleCycle',
      SimulationMode.pipeline: 'PipeLined',
      SimulationMode.multiCycle: 'MultiCycle',
      //SimulationMode.general: 'General',
    };
    final modelName = modelMap[mode] ?? 'SingleCycle';

    final Map<String, dynamic> requestBody = {
      'model': modelName,
      'initial_pc': initial_pc,
      'load_test_program': binCode == null && assemblyCode == null,
      'hazards_enabled': hazardsEnabled, // Y lo incluimos en el cuerpo de la petición
    };

    if (binCode != null && binCode.isNotEmpty) {
      requestBody['bin_code'] = base64Encode(binCode);
    }
    if (assemblyCode != null) {
      requestBody['assembly_code'] = assemblyCode;
    }
    
    _lastResetBody = requestBody;
    final response = await _send('POST', '/reset', json: requestBody);

    if (response.statusCode == 200) {
      // 1. Obtenemos el estado inicial del simulador (registros, PC, etc.).
      final initialState = SimulationState.fromJson(jsonDecode(utf8.decode(response.bodyBytes)),
          initial_pc: initial_pc);

      // 2. Establecemos un estado base para que las llamadas de memoria funcionen.
      _currentState = initialState;

      // 3. Consultamos las memorias en paralelo para mayor eficiencia.
      final results = await Future.wait([
        getInstructionMemory(),
        getDataMemory(),
      ]);

      // 4. Combinamos el estado inicial con las memorias obtenidas.
      _currentState = initialState.copyWith(
        instructionMemory: results[0].instructionMemory,
        dataMemory: results[1].dataMemory,
      );
      return _currentState!;
    } else {
      // ignore: avoid_print
      print('Error en la API /reset: ${response.statusCode}\n${response.body}');
      throw Exception('Failed to call reset API: ${response.statusCode}');
    }
  }

  @override
  Future<SimulationState> runUntil(List<int> breakpoints) async {
    _checkSession();
    if (_currentState == null) {
      throw Exception(
          "El estado del simulador no está inicializado. Llama a reset() primero.");
    }

    final stateBeforeRun = _currentState!;

    final response = await _send('POST', '/run', json: {'breakpoints': breakpoints});

    if (response.statusCode == 200) {
      final newState =
          SimulationState.fromJson(jsonDecode(utf8.decode(response.bodyBytes)));

      // La ejecución puede haber modificado la memoria de datos, así que la actualizamos.
      final dataMemory = (await getDataMemory()).dataMemory;

      // CORRECTO: Combinamos el nuevo estado con las memorias que ya teníamos.
      _currentState = newState.copyWith(
          // Mantenemos la memoria de instrucciones del estado anterior.
          instructionMemory: stateBeforeRun.instructionMemory,
          dataMemory: dataMemory);
      return _currentState!;
    } else {
      throw Exception('Failed to call runUntil API: ${response.statusCode}');
    }
  }
}

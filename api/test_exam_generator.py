from exam_generator import generate_exam_question

if __name__ == "__main__":
    seed = "1007"
    num_instr = 12
    result = generate_exam_question(seed=seed, num_instr=num_instr)
    import json
    print(json.dumps(result, indent=2, ensure_ascii=False))

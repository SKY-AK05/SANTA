use serde::{Deserialize, Serialize};
use std::collections::HashSet;

pub const DEFAULT_NUM_REGISTERS: usize = 48;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Instruction {
    pub op: String,
    pub s1: usize,
    pub s2: usize,
    pub dst: usize,
}

impl Instruction {
    pub fn from_raw(raw: &[serde_json::Value]) -> Option<Self> {
        if raw.len() != 4 {
            return None;
        }
        let op = raw[0].as_str()?.to_string();
        let s1 = raw[1].as_u64()? as usize;
        let s2 = raw[2].as_u64()? as usize;
        let dst = raw[3].as_u64()? as usize;
        Some(Self { op, s1, s2, dst })
    }
}

pub struct VM {
    pub num_registers: usize,
    pub value_limit: u128,
    pub registers: Vec<u128>,
}

impl VM {
    pub fn new(num_registers: usize, value_limit: u128) -> Self {
        Self {
            num_registers,
            value_limit,
            registers: vec![0; num_registers],
        }
    }

    pub fn reset(&mut self, starting_values: &[u128]) {
        self.registers.fill(0);
        for (i, &v) in starting_values.iter().enumerate() {
            if i < self.num_registers {
                self.registers[i] = v;
            }
        }
    }

    #[inline(always)]
    pub fn execute(&mut self, op: &str, s1: usize, s2: usize, dst: usize) -> Result<u128, &'static str> {
        if s1 >= self.num_registers || s2 >= self.num_registers || dst >= self.num_registers {
            return Err("Register index out of bounds");
        }
        let v1 = self.registers[s1];
        let v2 = self.registers[s2];

        let res = match op {
            "+" => v1.checked_add(v2).ok_or("Addition overflow")?,
            "-" => {
                if v1 < v2 {
                    return Err("Negative result");
                }
                v1 - v2
            }
            "*" => v1.checked_mul(v2).ok_or("Multiplication overflow")?,
            "/" => {
                if v2 == 0 {
                    return Err("Division by zero");
                }
                if v1 % v2 != 0 {
                    return Err("Non-exact division");
                }
                v1 / v2
            }
            _ => return Err("Invalid operator"),
        };

        if res > self.value_limit {
            return Err("Value exceeds limit");
        }

        self.registers[dst] = res;
        Ok(res)
    }

    pub fn validate_program(
        &mut self,
        starting_values: &[u128],
        targets: &[u128],
        instructions: &[Instruction],
    ) -> (bool, Option<String>) {
        self.reset(starting_values);
        let target_set: HashSet<u128> = targets.iter().copied().collect();
        let mut satisfied = HashSet::new();

        for &sv in starting_values {
            if target_set.contains(&sv) {
                satisfied.insert(sv);
            }
        }

        for (idx, inst) in instructions.iter().enumerate() {
            match self.execute(&inst.op, inst.s1, inst.s2, inst.dst) {
                Ok(val) => {
                    if target_set.contains(&val) {
                        satisfied.insert(val);
                    }
                }
                Err(err) => {
                    return (false, Some(format!("Step {}: {}", idx, err)));
                }
            }
        }

        if satisfied.len() == target_set.len() {
            (true, None)
        } else {
            let missing = target_set.len() - satisfied.len();
            (false, Some(format!("Missing {} target(s)", missing)))
        }
    }
}

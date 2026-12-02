use crate::vm::{Instruction, VM};
use std::collections::{HashMap, HashSet};

pub struct Pruner;

impl Pruner {
    pub fn prune(
        starting_values: &[u128],
        targets: &[u128],
        instructions: &[Instruction],
        num_registers: usize,
        value_limit: u128,
    ) -> Vec<Instruction> {
        let mut vm = VM::new(num_registers, value_limit);
        vm.reset(starting_values);

        let target_set: HashSet<u128> = targets.iter().copied().collect();
        let mut history: Vec<(Vec<u128>, usize, u128)> = Vec::with_capacity(instructions.len());

        for inst in instructions {
            let res = vm.execute(&inst.op, inst.s1, inst.s2, inst.dst).unwrap_or(0);
            history.push((vm.registers.clone(), inst.dst, res));
        }

        let mut live_indices = HashSet::new();
        let mut unmet: HashSet<u128> = target_set
            .into_iter()
            .filter(|t| !starting_values.contains(t))
            .collect();
        let mut needed_at_step: HashMap<usize, HashSet<usize>> = HashMap::new();
        needed_at_step.insert(instructions.len(), HashSet::new());

        for step in (0..instructions.len()).rev() {
            let inst = &instructions[step];
            let (_, dst, val) = &history[step];
            let next_needed = needed_at_step.get(&(step + 1)).unwrap().clone();

            let mut is_needed = false;
            if unmet.contains(val) {
                is_needed = true;
                unmet.remove(val);
            } else if next_needed.contains(dst) {
                is_needed = true;
            }

            let mut current_needed = next_needed;
            if is_needed {
                live_indices.insert(step);
                current_needed.remove(dst);
                current_needed.insert(inst.s1);
                current_needed.insert(inst.s2);
            }
            needed_at_step.insert(step, current_needed);
        }

        let pruned: Vec<Instruction> = instructions
            .iter()
            .enumerate()
            .filter(|(i, _)| live_indices.contains(i))
            .map(|(_, inst)| inst.clone())
            .collect();

        // Verify pruned validity
        let (ok, _) = vm.validate_program(starting_values, targets, &pruned);
        if ok {
            pruned
        } else {
            instructions.to_vec()
        }
    }
}

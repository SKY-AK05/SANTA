pub mod pruner;
pub mod vm;

use serde::{Deserialize, Serialize};
use std::ffi::{CStr, CString};
use std::os::raw::c_char;
use vm::{Instruction, VM};

#[derive(Deserialize)]
struct ValidationRequest {
    starting_values: Vec<u128>,
    targets: Vec<u128>,
    value_limit: u128,
    num_registers: usize,
    program: Vec<Vec<serde_json::Value>>,
}

#[derive(Serialize)]
struct ValidationResponse {
    valid: bool,
    error: Option<String>,
}

#[no_mangle]
pub extern "C" fn rust_validate_json(request_json: *const c_char) -> *mut c_char {
    if request_json.is_null() {
        return std::ptr::null_mut();
    }

    let c_str = unsafe { CStr::from_ptr(request_json) };
    let json_str = match c_str.to_str() {
        Ok(s) => s,
        Err(_) => return std::ptr::null_mut(),
    };

    let req: ValidationRequest = match serde_json::from_str(json_str) {
        Ok(r) => r,
        Err(e) => {
            let res = ValidationResponse {
                valid: false,
                error: Some(format!("JSON parse error: {}", e)),
            };
            let out = serde_json::to_string(&res).unwrap_or_default();
            return CString::new(out).unwrap().into_raw();
        }
    };

    let mut instructions = Vec::with_capacity(req.program.len());
    for raw in &req.program {
        if let Some(inst) = Instruction::from_raw(raw) {
            instructions.push(inst);
        } else {
            let res = ValidationResponse {
                valid: false,
                error: Some("Invalid instruction format".to_string()),
            };
            let out = serde_json::to_string(&res).unwrap_or_default();
            return CString::new(out).unwrap().into_raw();
        }
    }

    let mut vm = VM::new(req.num_registers, req.value_limit);
    let (valid, error) = vm.validate_program(&req.starting_values, &req.targets, &instructions);

    let res = ValidationResponse { valid, error };
    let out = serde_json::to_string(&res).unwrap_or_default();
    CString::new(out).unwrap().into_raw()
}

#[no_mangle]
pub extern "C" fn rust_free_string(s: *mut c_char) {
    if !s.is_null() {
        unsafe {
            let _ = CString::from_raw(s);
        }
    }
}

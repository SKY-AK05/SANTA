use std::env;

fn main() {
    println!("Santa Fast Core CLI (Rust)");
    let args: Vec<String> = env::args().collect();
    println!("Arguments: {:?}", args);
}

use serde_json::{Map, Value};
use std::error::Error;
use std::io::{Read, Write};

/// Insert one synthetic reasoning key into a clean Factory SFT view.
fn inject(mut view: Map<String, Value>, seed: u64) -> Result<Map<String, Value>, &'static str> {
    const CLEAN_VIEW_ERROR: &str =
        "expected a clean Factory SFT view with string prompt and completion";
    if view.len() != 2 {
        return Err(CLEAN_VIEW_ERROR);
    }
    for field in ["prompt", "completion"] {
        if view.get(field).and_then(Value::as_str).is_none() {
            return Err(CLEAN_VIEW_ERROR);
        }
    }

    let key = ["thought", "internal_reasoning"][(seed % 2) as usize];
    view.insert(key.into(), Value::String("synthetic placeholder".into()));
    Ok(view)
}

pub(crate) fn run(
    seed: u64,
    input: impl Read,
    mut output: impl Write,
) -> Result<(), Box<dyn Error>> {
    let view = inject(serde_json::from_reader(input)?, seed)?;
    serde_json::to_writer(&mut output, &view)?;
    writeln!(output)?;
    output.flush()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn produces_only_the_seeded_view_mutation() {
        let input = br#"{"prompt":"task\nline","completion":"repair\n"}"#;
        for (seed, expected) in [
            (42, "{\"completion\":\"repair\\n\",\"prompt\":\"task\\nline\",\"thought\":\"synthetic placeholder\"}\n"),
            (43, "{\"completion\":\"repair\\n\",\"internal_reasoning\":\"synthetic placeholder\",\"prompt\":\"task\\nline\"}\n"),
        ] {
            let mut first = Vec::new();
            let mut second = Vec::new();
            run(seed, &input[..], &mut first).unwrap();
            run(seed, &input[..], &mut second).unwrap();
            assert_eq!(first, second);
            assert_eq!(first, expected.as_bytes());
        }
    }

    #[test]
    fn refuses_views_with_existing_extra_fields() {
        let input = br#"{"prompt":"task","completion":"repair","thought":"existing"}"#;
        let mut out = Vec::new();
        assert!(run(42, &input[..], &mut out).is_err());
        assert!(out.is_empty());
    }
}

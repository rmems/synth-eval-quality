use std::error::Error;
use std::io::{self, BufRead, Write};

mod curate_v1;

const SQL_ROW_LIMIT: usize = 1024;

#[derive(Clone, Copy)]
struct Row {
    customer: u64,
    count: u64,
}

fn counterexamples(rows: &[Row], seed: u64) -> Option<[Vec<Row>; 5]> {
    let zeroes: Vec<_> = (0..rows.len()).filter(|&i| rows[i].count == 0).collect();
    if zeroes.len() < 2 {
        return None;
    }
    // Keep the original pair order so existing seeds still choose the same swap.
    let swaps = || {
        (0..rows.len())
            .flat_map(|i| (i + 1..rows.len()).map(move |j| (i, j)))
            .filter(|&(i, j)| rows[i].count != rows[j].count)
    };
    let swap_count = swaps().count();
    if swap_count == 0 {
        return None;
    }
    let (i, j) = swaps().nth((seed % swap_count as u64) as usize)?;
    let mut swapped = rows.to_vec();
    swapped[i].count = rows[j].count;
    swapped[j].count = rows[i].count;

    let i = (seed % zeroes.len() as u64) as usize;
    let mut duplicate = rows.to_vec();
    duplicate[zeroes[(i + 1) % zeroes.len()]] = rows[zeroes[i]];

    let mut missing = rows.to_vec();
    missing.remove(zeroes[(seed % zeroes.len() as u64) as usize]);

    let mut permutation = rows.to_vec();
    permutation.rotate_left(1 + (seed % (rows.len() - 1) as u64) as usize);
    Some([rows.to_vec(), swapped, duplicate, missing, permutation])
}

fn main() -> Result<(), Box<dyn Error>> {
    let mut args = std::env::args().skip(1);
    match args.next().as_deref() {
        Some("curate-v1") => {
            let seed = args
                .next()
                .ok_or("usage: synth-eval-quality curate-v1 SEED")?;
            if args.next().is_some() {
                return Err("usage: synth-eval-quality curate-v1 SEED".into());
            }
            curate_v1::run(seed.parse()?, io::stdin().lock(), io::stdout().lock())
        }
        Some(seed) => run_sql(seed.parse()?),
        None => Err("usage: synth-eval-quality SEED | curate-v1 SEED".into()),
    }
}

fn read_sql_rows(input: impl BufRead) -> Result<Vec<Row>, Box<dyn Error>> {
    let mut rows = Vec::new();
    for line in input.lines().take(SQL_ROW_LIMIT + 1) {
        let line = line?;
        let (customer, count) = line.split_once('\t').ok_or("expected two TSV columns")?;
        rows.push(Row {
            customer: customer.parse()?,
            count: count.parse()?,
        });
    }
    if rows.len() > SQL_ROW_LIMIT {
        return Err(format!("SQL diagnostics support at most {SQL_ROW_LIMIT} rows").into());
    }
    rows.sort_by_key(|row| row.customer);
    if rows
        .windows(2)
        .any(|pair| pair[0].customer == pair[1].customer)
    {
        return Err("baseline contains duplicate customer IDs".into());
    }
    Ok(rows)
}

fn run_sql(seed: u64) -> Result<(), Box<dyn Error>> {
    let rows = read_sql_rows(io::stdin().lock())?;
    let cases =
        counterexamples(&rows, seed).ok_or("need unequal counts and two zero-count customers")?;
    let mut output = io::BufWriter::new(io::stdout().lock());
    for (index, rows) in cases.into_iter().enumerate() {
        let id = format!("sql-grader-v1-{seed}-{index}");
        for row in rows {
            writeln!(output, "{id}\t{}\t{}", row.customer, row.count)?;
        }
    }
    output.flush()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mutations_isolate_grader_shortcuts() {
        let baseline = [(1, 0), (2, 0), (3, 5), (4, 2)];
        let rows = baseline.map(|(customer, count)| Row { customer, count });
        let cases = counterexamples(&rows, 42).unwrap();
        let pairs = cases.map(|rows| {
            rows.into_iter()
                .map(|row| (row.customer, row.count))
                .collect::<Vec<_>>()
        });

        assert_eq!(pairs[0], baseline);
        assert_eq!(pairs[1], [(1, 0), (2, 5), (3, 0), (4, 2)]);
        assert_eq!(pairs[2], [(1, 0), (1, 0), (3, 5), (4, 2)]);
        assert_eq!(pairs[3], [(2, 0), (3, 5), (4, 2)]);
        assert_ne!(pairs[4], baseline);
        let mut sorted = pairs[4].clone();
        sorted.sort_unstable();
        assert_eq!(sorted, baseline);

        // Omitting a zero-count customer preserves the total for either choice.
        let other_missing = &counterexamples(&rows, 43).unwrap()[3];
        assert_eq!(
            other_missing
                .iter()
                .map(|row| (row.customer, row.count))
                .collect::<Vec<_>>(),
            [(1, 0), (3, 5), (4, 2)]
        );
        for rows in &pairs {
            assert_eq!(rows.iter().map(|(_, count)| count).sum::<u64>(), 7);
        }
    }

    #[test]
    fn rejects_input_without_mutation_prerequisites() {
        assert!(counterexamples(&[], 42).is_none());
    }
}

use std::error::Error;
use std::io::{self, BufRead, Write};

#[derive(Clone, Copy)]
struct Row {
    customer: u64,
    count: u64,
}

fn counterexamples(rows: &[Row], seed: u64) -> Option<[Vec<Row>; 5]> {
    let swaps: Vec<_> = (0..rows.len())
        .flat_map(|i| (i + 1..rows.len()).map(move |j| (i, j)))
        .filter(|&(i, j)| rows[i].count != rows[j].count)
        .collect();
    let zeroes: Vec<_> = (0..rows.len()).filter(|&i| rows[i].count == 0).collect();
    if swaps.is_empty() || zeroes.len() < 2 {
        return None;
    }
    let (i, j) = swaps[(seed % swaps.len() as u64) as usize];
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
    let seed: u64 = std::env::args()
        .nth(1)
        .ok_or("usage: synth-eval-quality SEED")?
        .parse()?;
    let mut rows = Vec::new();
    for line in io::stdin().lock().lines() {
        let line = line?;
        let (customer, count) = line.split_once('\t').ok_or("expected two TSV columns")?;
        rows.push(Row {
            customer: customer.parse()?,
            count: count.parse()?,
        });
    }
    rows.sort_by_key(|row| row.customer);
    if rows
        .windows(2)
        .any(|pair| pair[0].customer == pair[1].customer)
    {
        return Err("baseline contains duplicate customer IDs".into());
    }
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
        let rows = [0, 0, 5, 2].map(|count| Row { customer: 0, count });
        let rows = std::array::from_fn::<_, 4, _>(|i| Row {
            customer: i as u64 + 1,
            ..rows[i]
        });
        let cases = counterexamples(&rows, 42).unwrap();
        assert_eq!(cases.each_ref().map(Vec::len), [4, 4, 4, 3, 4]);
        for rows in cases {
            assert_eq!(rows.iter().map(|row| row.count).sum::<u64>(), 7);
        }
    }

    #[test]
    fn rejects_input_without_mutation_prerequisites() {
        assert!(counterexamples(&[], 42).is_none());
    }
}

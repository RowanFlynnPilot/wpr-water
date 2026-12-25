import { FUNDING_PROGRAM, fmtDollars } from '../format.js'

// One row per project per state fiscal year, as DNR lists it. Never summed:
// a list is an estimate, and a project can sit on two years' lists.
export default function FundingTable({ caption, projects, system }) {
  return (
    <>
      <p className="scroll-hint" aria-hidden="true">
        swipe sideways to see the full table →
      </p>
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Table; scrolls sideways">
        <table className="board">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr>
              <th scope="col">{system ? 'System and project' : 'Project'}</th>
              <th scope="col">List</th>
              <th scope="col" className="num">Requested cost</th>
              <th scope="col" className="num">Loan</th>
              <th scope="col" className="num">Forgiveness</th>
            </tr>
          </thead>
          <tbody>
            {projects.map((p) => (
              <tr key={p.sfy + p.project_number}>
                <td>
                  {system && system(p)}
                  <div className={system ? 'result-meta' : undefined}>
                    {p.program === 'LSL'
                      ? `Lead service line replacement (DNR scope: ${p.scope})`
                      : p.description || 'No description on the list'}{' '}
                    · project {p.project_number}
                  </div>
                </td>
                <td>
                  {p.sfy}
                  <div className="result-meta">{FUNDING_PROGRAM[p.program]}</div>
                </td>
                <td className="num mono">{fmtDollars(p.requested_cost)}</td>
                <td className="num mono">{fmtDollars(p.loan_amount)}</td>
                <td className="num mono">
                  {fmtDollars(p.total_forgiveness)}
                  {p.ec_forgiveness > 0 && (
                    <div className="result-meta">
                      {fmtDollars(p.ec_forgiveness)} from federal emerging-contaminants money
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

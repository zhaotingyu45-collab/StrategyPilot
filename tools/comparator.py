def rank(task, results):
    def key(item):
        row = results[item]["simulation"]["scenarios"]["neutral"]
        score = row["platform_cost"] if task.objective == "min_platform_cost" else -row["net_profit"]
        return score, results[item]["candidate_id"]

    return sorted((rid for rid, row in results.items() if row["validation"]["passed"]), key=key)


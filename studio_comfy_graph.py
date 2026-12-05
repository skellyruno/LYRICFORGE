"""Check that every required workflow input can influence the declared output."""


def validate_output_graph(graph, output, required):
    # ComfyUI API links are top-level input pairs [node id, output index].
    # Other nested values are opaque custom-node data, not inferred links.
    visiting, visited, tokens = set(), set(), set()

    def collect(value):
        if isinstance(value, str):
            if value in required:
                tokens.add(value)
        elif isinstance(value, list):
            for item in value:
                collect(item)
        elif isinstance(value, dict):
            for item in value.values():
                collect(item)

    def visit(node_id):
        if node_id in visiting:
            raise ValueError('Workflow contains a cycle upstream of its output')
        if node_id in visited:
            return
        if node_id not in graph:
            raise ValueError('Workflow output depends on a missing node')
        visiting.add(node_id)
        for value in graph[node_id]['inputs'].values():
            if (isinstance(value, list) and len(value) == 2
                    and isinstance(value[0], str) and value[0].isdigit()
                    and type(value[1]) is int):
                if value[1] < 0:
                    raise ValueError('Invalid workflow output socket')
                visit(value[0])
            else:
                collect(value)
        visiting.remove(node_id)
        visited.add(node_id)

    visit(output)
    if required - tokens:
        raise ValueError('Workflow must bind every declared input upstream of the output')
    return {'reachable_nodes': len(visited), 'total_nodes': len(graph)}

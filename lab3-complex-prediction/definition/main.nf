#!/usr/bin/env nextflow

// Boltz-2 complex prediction as an AWS HealthOmics private workflow.
// One task per Boltz YAML file under params.input_dir. Each YAML describes one
// target-binder complex (chain A = target, chain B = binder).

nextflow.enable.dsl = 2

process Boltz2Predict {
    tag "${input_yaml.baseName}"
    label 'boltz'
    cpus 4
    memory '16 GB'
    maxRetries 1
    // Accelerator bundle: HealthOmics searches G5 (A10G) and G6 (L4) for capacity.
    // For faster runs use 'nvidia-l40s' (G6e) instead.
    accelerator 1, type: 'nvidia-l4-a10g'
    publishDir "/mnt/workflow/pubdir/${input_yaml.baseName}"

    input:
    path input_yaml
    path boltz_parameters

    output:
    path "*_model_*.cif", emit: structures
    path "confidence_*_model_*.json", emit: confidence
    path "pae_*_model_*.npz", emit: pae
    path "plddt_*_model_*.npz", optional: true, emit: plddt

    script:
    // Run parameters can arrive as strings, so compare the text value.
    def msa_flag = params.use_msa_server.toString().toBoolean() ? '--use_msa_server' : ''
    """
    set -euxo pipefail

    # Build a writable Boltz cache from the staged model so Boltz never reaches
    # the internet (HealthOmics tasks have no egress). Boltz decides whether to
    # download the CCD from whether <cache>/mols.tar EXISTS (the file), and
    # whether to extract it from whether <cache>/mols EXISTS (the directory), so
    # provide BOTH: link the tar in to satisfy the download check, and extract it
    # to satisfy the extract check. Also link the checkpoints.
    mkdir -p boltz_cache
    for f in ${boltz_parameters}/*.ckpt; do
        ln -s "\$(readlink -f "\$f")" boltz_cache/
    done
    ln -s "\$(readlink -f ${boltz_parameters}/mols.tar)" boltz_cache/mols.tar
    /usr/bin/tar -xf ${boltz_parameters}/mols.tar -C boltz_cache

    mkdir -p output
    /opt/venv/bin/boltz predict ${input_yaml} \\
        --cache boltz_cache \\
        --out_dir output \\
        --write_full_pae \\
        ${msa_flag}

    # Flatten the prediction files so each candidate publishes to
    # <pubdir>/<yaml basename>/<name>_model_0.cif, confidence_..., pae_...
    find output -path '*/predictions/*' -type f -exec cp {} . \\;
    ls -l
    """
}

workflow {
    input_dir = params.input_dir.toString().replaceAll('/+$', '')
    input_channel = Channel.fromPath("${input_dir}/*.yaml", checkIfExists: true)
    model_dir = Channel.value(file(params.boltz_parameters, type: 'dir'))

    input_channel.view { "Boltz input: ${it}" }

    Boltz2Predict(input_channel, model_dir)
}

#!/bin/zsh

# not-used processing is done directly in python

# Default paths for -p argument
typeset -A PATH_MAP
PATH_MAP=(
  cvs  "/Users/max/cvsrepo/"
  work "/Users/max/work/"
)

ARGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    -p)
      shift
      if [[ -n "${PATH_MAP[$1]}" ]]; then
        ARGS+=("-p" "${PATH_MAP[$1]}")
      else
        ARGS+=("-p" "$1")
      fi
      ;;
    --term|--index|--filter_ext|--fields|-q)
      key="$1"
      shift
      # --fields can have multiple values
      if [[ "$key" == "--fields" ]]; then
        while [[ "$1" && "$1" != -* ]]; do
          ARGS+=("$1")
          shift
        done
        ARGS=("${(@f)}--fields ${ARGS[@]}") # Rebuild with --fields prefix
        continue
      fi
      ARGS+=("$key" "$1")
      ;;
    -*)
      # Unknown option, just pass through
      ARGS+=("$1")
      ;;
    *)
      # Positional argument, assume it's a search query
      ARGS+=("-q" "$1")
      ;;
  esac
  shift
done

echo "ARGS: ${ARGS[*]}" >> elastic_args.log

# Call the python script with the processed arguments
/Users/max/.pyenv/versions/elasticserver/bin/python /Users/max/projects/filesearch-elastic/elastic_search_cli.py "${ARGS[@]}"

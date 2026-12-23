package api

import (
	"encoding/hex"
	"encoding/json"
	"net/http"
	"strconv"
	"strings"

	"github.com/ethpandaops/dora/dbtypes"
	"github.com/ethpandaops/dora/services"
	"github.com/gorilla/mux"
	"github.com/sirupsen/logrus"
)

type ApiWithdrawalCredentialsResponseV1 struct {
	PublicKey      string `json:"publickey"`
	ValidatorIndex uint64 `json:"validatorindex"`
}

// ApiWithdrawalCredentialsValidators godoc
// @Summary Get all validators that have a specific withdrawal credentials
// @Tags Validator
// @Produce  json
// @Param withdrawalCredentialsOrEth1address path string true "Provide a withdrawal credential or an eth1 address with an optional 0x prefix". It can also be a valid ENS name.
// @Param  limit query int false "Limit the number of results, maximum: 2000" default(2000)
// @Param offset query int false "Offset the number of results" default(0)
// @Success 200 {object} ApiResponse{data=[]ApiWithdrawalCredentialsResponseV1}
// @Failure 400 {object} ApiResponse
// @Router /v1/validator/withdrawalCredentials/{withdrawalCredentialsOrEth1address} [get]
// @ID getWithdrawalCredentialsValidators
func ApiWithdrawalCredentialsValidatorsV1(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json")
	q := r.URL.Query()
	limitQuery := q.Get("limit")
	offsetQuery := q.Get("offset")

	limit, err := strconv.ParseInt(limitQuery, 10, 64)
	if err != nil {
		limit = 2000
	}

	offset, err := strconv.ParseInt(offsetQuery, 10, 64)
	if err != nil {
		offset = 0
	}

	if offset < 0 {
		offset = 0
	}

	if limit > 2000 || limit <= 0 {
		limit = 2000
	}

	vars := mux.Vars(r)
	search := vars["withdrawalCredentialsOrEth1address"]
	searchBytes, err := hex.DecodeString(strings.Replace(search, "0x", "", -1))
	if err != nil || (len(searchBytes) != 20 && len(searchBytes) != 32) {
		sendBadRequestResponse(w, r.URL.String(), "invalid address or withdrawal credentials provided")
		return
	}

	filter := &dbtypes.ValidatorFilter{}

	if len(searchBytes) == 20 {
		filter.WithdrawalAddress = searchBytes
	} else {
		filter.WithdrawalCreds = searchBytes
	}

	relevantValidators, _ := services.GlobalBeaconService.GetFilteredValidatorSet(filter, true)

	start, end := withdrawalPageBounds(len(relevantValidators), offset, limit)
	relevantValidators = relevantValidators[start:end]

	data := []*ApiWithdrawalCredentialsResponseV1{}
	for _, validator := range relevantValidators {
		data = append(data, &ApiWithdrawalCredentialsResponseV1{
			PublicKey:      validator.Validator.PublicKey.String(),
			ValidatorIndex: uint64(validator.Index),
		})
	}

	j := json.NewEncoder(w)
	response := &ApiResponse{}
	response.Status = "OK"
	response.Data = data

	err = j.Encode(response)
	if err != nil {
		sendServerErrorResponse(w, r.URL.String(), "could not serialize data results")
		logrus.Errorf("error serializing json data for API %v route: %v", r.URL, err)
	}
}

// withdrawalPageBounds returns safe indices for offset/limit pagination.
func withdrawalPageBounds(length int, offset, limit int64) (int, int) {
	if offset < 0 {
		offset = 0
	}
	if offset >= int64(length) {
		return length, length
	}
	start := int(offset)
	remaining := length - start
	if limit <= 0 || limit > int64(remaining) {
		return start, length
	}
	return start, start + int(limit)
}
